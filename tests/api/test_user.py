# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2017-2026 Alban 'spl0k' Féron
#                    2017 Óscar García Amor
#
# Distributed under terms of the GNU AGPLv3 license.

import unittest
from unittest.mock import patch

from supysonic.auth.exceptions import AuthProviderError
from supysonic.config import AuthSection
from supysonic.db.models import User
from supysonic.scrobblers.listenbrainz.models import ListenBrainzLink

from ..auth.fakes import WritableFakeAuthProvider
from ..utils import hexlify
from .apitestbase import ApiTestBase


class UserTestCase(ApiTestBase):
    def test_get_user(self):
        # missing username
        self._make_request("getUser", error=10)

        # non-existent user
        self._make_request("getUser", {"username": "non existent"}, error=70)

        # self
        rv, child = self._make_request("getUser", {"username": "alice"}, tag="user")
        self.assertEqual(child.get("username"), "alice")
        self.assertEqual(child.get("adminRole"), "true")

        # other
        rv, child = self._make_request("getUser", {"username": "bob"}, tag="user")
        self.assertEqual(child.get("username"), "bob")
        self.assertEqual(child.get("adminRole"), "false")

        # self from non-admin
        rv, child = self._make_request(
            "getUser", {"u": "bob", "p": "B0b", "username": "bob"}, tag="user"
        )
        self.assertEqual(child.get("username"), "bob")
        self.assertEqual(child.get("adminRole"), "false")

        # other from non-admin
        self._make_request(
            "getUser", {"u": "bob", "p": "B0b", "username": "alice"}, error=50
        )

    def test_scrobbling_enabled(self):
        # Any loaded scrobbler the user is linked to turns it on: ListenBrainz
        # alone used to report false, only Last.fm being looked at
        rv, child = self._make_request("getUser", {"username": "alice"}, tag="user")
        self.assertEqual(child.get("scrobblingEnabled"), "false")

        ListenBrainzLink.create(
            user=User.get(name="alice"), token="0" * 36, token_valid=True
        )

        rv, child = self._make_request("getUser", {"username": "alice"}, tag="user")
        self.assertEqual(child.get("scrobblingEnabled"), "true")

    def test_get_users(self):
        # non-admin
        self._make_request("getUsers", {"u": "bob", "p": "B0b"}, error=50)

        # admin
        rv, child = self._make_request("getUsers", tag="users")
        self.assertEqual(len(child), 2)
        self.assertIsNotNone(self._find(child, "./user[@username='alice']"))
        self.assertIsNotNone(self._find(child, "./user[@username='bob']"))

    def test_create_user(self):
        # non admin
        self._make_request("createUser", {"u": "bob", "p": "B0b"}, error=50)

        # missing params, testing every combination, maybe overkill
        self._make_request("createUser", error=10)
        self._make_request("createUser", {"username": "user"}, error=10)
        self._make_request("createUser", {"password": "pass"}, error=10)
        self._make_request("createUser", {"email": "email@example.com"}, error=10)
        self._make_request(
            "createUser", {"username": "user", "email": "email@example.com"}, error=10
        )
        self._make_request(
            "createUser", {"password": "pass", "email": "email@example.com"}, error=10
        )

        # duplicate
        self._make_request(
            "createUser",
            {"username": "bob", "password": "pass", "email": "me@bob.com"},
            error=0,
        )

        # test we only got our two initial users
        rv, child = self._make_request("getUsers", tag="users")
        self.assertEqual(len(child), 2)

        # create users
        self._make_request(
            "createUser",
            {
                "username": "charlie",
                "password": "Ch4rl1e",
                "email": "unicorn@example.com",
                "adminRole": True,
            },
            skip_post=True,
        )
        rv, child = self._make_request("getUser", {"username": "charlie"}, tag="user")
        self.assertEqual(child.get("username"), "charlie")
        self.assertEqual(child.get("email"), "unicorn@example.com")
        self.assertEqual(child.get("adminRole"), "true")
        self.assertEqual(child.get("jukeboxRole"), "true")  # admin gives full control

        self._make_request(
            "createUser",
            {
                "username": "dave",
                "password": "Dav3",
                "email": "dave@example.com",
                "jukeboxRole": True,
            },
            skip_post=True,
        )
        rv, child = self._make_request("getUser", {"username": "dave"}, tag="user")
        self.assertEqual(child.get("username"), "dave")
        self.assertEqual(child.get("email"), "dave@example.com")
        self.assertEqual(child.get("adminRole"), "false")
        self.assertEqual(child.get("jukeboxRole"), "true")

        self._make_request(
            "createUser",
            {"username": "eve", "password": "3ve", "email": "eve@example.com"},
            skip_post=True,
        )
        rv, child = self._make_request("getUser", {"username": "eve"}, tag="user")
        self.assertEqual(child.get("username"), "eve")
        self.assertEqual(child.get("email"), "eve@example.com")
        self.assertEqual(child.get("adminRole"), "false")
        self.assertEqual(child.get("jukeboxRole"), "false")

        rv, child = self._make_request("getUsers", tag="users")
        self.assertEqual(len(child), 5)

    def test_create_user_without_email(self):
        # the email is optional, unlike what the spec mandates
        self._make_request(
            "createUser",
            {"username": "frank", "password": "Fr4nk"},
            skip_post=True,
        )
        rv, child = self._make_request("getUser", {"username": "frank"}, tag="user")
        self.assertEqual(child.get("username"), "frank")
        self.assertEqual(child.get("email"), "")

        # an empty one is just as good as an absent one
        self._make_request(
            "createUser",
            {"username": "grace", "password": "Gr4ce", "email": ""},
            skip_post=True,
        )
        rv, child = self._make_request("getUser", {"username": "grace"}, tag="user")
        self.assertEqual(child.get("email"), "")

    def test_create_user_invalid_email(self):
        self._make_request(
            "createUser",
            {"username": "heidi", "password": "H31d1", "email": "lolnope"},
            error=0,
        )
        rv, child = self._make_request("getUsers", tag="users")
        self.assertEqual(len(child), 2)

    def test_delete_user(self):
        # non admin
        self._make_request(
            "deleteUser", {"u": "bob", "p": "B0b", "username": "alice"}, error=50
        )

        # missing param
        self._make_request("deleteUser", error=10)

        # non existing
        self._make_request("deleteUser", {"username": "charlie"}, error=70)

        # test we still got our two initial users
        rv, child = self._make_request("getUsers", tag="users")
        self.assertEqual(len(child), 2)

        # delete user
        self._make_request("deleteUser", {"username": "bob"}, skip_post=True)
        rv, child = self._make_request("getUsers", tag="users")
        self.assertEqual(len(child), 1)

    def test_change_password(self):
        # missing parameter
        self._make_request("changePassword", error=10)
        self._make_request("changePassword", {"username": "alice"}, error=10)
        self._make_request("changePassword", {"password": "newpass"}, error=10)

        # admin change self
        self._make_request(
            "changePassword",
            {"username": "alice", "password": "newpass"},
            skip_post=True,
        )
        self._make_request("ping", error=40)
        self._make_request("ping", {"u": "alice", "p": "newpass"})
        self._make_request(
            "changePassword",
            {"u": "alice", "p": "newpass", "username": "alice", "password": "Alic3"},
            skip_post=True,
        )

        # admin change other
        self._make_request(
            "changePassword", {"username": "bob", "password": "newbob"}, skip_post=True
        )
        self._make_request("ping", {"u": "bob", "p": "B0b"}, error=40)
        self._make_request("ping", {"u": "bob", "p": "newbob"})

        # non-admin change self
        self._make_request(
            "changePassword",
            {"u": "bob", "p": "newbob", "username": "bob", "password": "B0b"},
            skip_post=True,
        )
        self._make_request("ping", {"u": "bob", "p": "newbob"}, error=40)
        self._make_request("ping", {"u": "bob", "p": "B0b"})

        # non-admin change other
        self._make_request(
            "changePassword",
            {"u": "bob", "p": "B0b", "username": "alice", "password": "newpass"},
            skip_post=True,
            error=50,
        )
        self._make_request("ping", {"u": "alice", "p": "newpass"}, error=40)
        self._make_request("ping")

        # change non existing
        self._make_request(
            "changePassword", {"username": "nonexsistent", "password": "pass"}, error=70
        )

        # non ASCII chars
        self._make_request(
            "changePassword",
            {"username": "alice", "password": "новыйпароль"},
            skip_post=True,
        )
        self._make_request("ping", {"u": "alice", "p": "новыйпароль"})
        self._make_request(
            "changePassword",
            {
                "username": "alice",
                "password": "Alic3",
                "u": "alice",
                "p": "новыйпароль",
            },
            skip_post=True,
        )

        # non ASCII in hex encoded password
        self._make_request(
            "changePassword",
            {"username": "alice", "password": "enc:" + hexlify("новыйпароль")},
            skip_post=True,
        )
        self._make_request("ping", {"u": "alice", "p": "новыйпароль"})

        # new password starting with 'enc:' followed by non hex chars
        self._make_request(
            "changePassword",
            {
                "username": "alice",
                "password": "enc:randomstring",
                "u": "alice",
                "p": "новыйпароль",
            },
            skip_post=True,
        )
        self._make_request("ping", {"u": "alice", "p": "enc:randomstring"})

    def test_update_user(self):
        # non admin
        self._make_request(
            "updateUser", {"u": "bob", "p": "B0b", "username": "alice"}, error=50
        )

        # missing param
        self._make_request("updateUser", error=10)

        # non existing
        self._make_request("updateUser", {"username": "charlie"}, error=70)

        self._make_request(
            "updateUser",
            {"username": "bob", "email": "email@email.em", "jukeboxRole": True},
        )
        rv, child = self._make_request("getUser", {"username": "bob"}, tag="user")
        self.assertEqual(child.get("email"), "email@email.em")
        self.assertEqual(child.get("adminRole"), "false")
        self.assertEqual(child.get("jukeboxRole"), "true")

        self._make_request(
            "updateUser", {"username": "bob", "email": "example@email.com"}
        )
        rv, child = self._make_request("getUser", {"username": "bob"}, tag="user")
        self.assertEqual(child.get("email"), "example@email.com")
        self.assertEqual(child.get("adminRole"), "false")
        self.assertEqual(child.get("jukeboxRole"), "true")

        self._make_request("updateUser", {"username": "bob", "adminRole": True})
        rv, child = self._make_request("getUser", {"username": "bob"}, tag="user")
        self.assertEqual(child.get("email"), "example@email.com")
        self.assertEqual(child.get("adminRole"), "true")
        self.assertEqual(child.get("jukeboxRole"), "true")

        # updateUser can also change the password
        self._make_request(
            "updateUser", {"username": "bob", "password": "newb0b"}, skip_post=True
        )
        self._make_request("ping", {"u": "bob", "p": "B0b"}, error=40)
        self._make_request("ping", {"u": "bob", "p": "newb0b"})

    def test_update_user_email(self):
        self._make_request("updateUser", {"username": "bob", "email": "b0b@bob.com"})
        rv, child = self._make_request("getUser", {"username": "bob"}, tag="user")
        self.assertEqual(child.get("email"), "b0b@bob.com")

        # an invalid address is rejected and changes nothing
        self._make_request(
            "updateUser", {"username": "bob", "email": "lolnope"}, error=0
        )
        rv, child = self._make_request("getUser", {"username": "bob"}, tag="user")
        self.assertEqual(child.get("email"), "b0b@bob.com")

        # an absent address leaves the current one alone
        self._make_request("updateUser", {"username": "bob", "jukeboxRole": True})
        rv, child = self._make_request("getUser", {"username": "bob"}, tag="user")
        self.assertEqual(child.get("email"), "b0b@bob.com")

        # ... while an empty one clears it
        self._make_request("updateUser", {"username": "bob", "email": ""})
        rv, child = self._make_request("getUser", {"username": "bob"}, tag="user")
        self.assertEqual(child.get("email"), "")

    def test_role_parsing(self):
        # every recognized spelling grants the role, rather than silently
        # falling back to False
        for i, value in enumerate(("true", "True", "TRUE", "yes", "on", "1")):
            username = f"admin{i}"
            self._make_request(
                "createUser",
                {
                    "username": username,
                    "password": "p4ssword",
                    "email": f"{username}@example.com",
                    "adminRole": value,
                },
                skip_post=True,
            )
            rv, child = self._make_request(
                "getUser", {"username": username}, tag="user"
            )
            self.assertEqual(child.get("adminRole"), "true", value)

        for i, value in enumerate(("false", "False", "no", "off", "0")):
            username = f"plain{i}"
            self._make_request(
                "createUser",
                {
                    "username": username,
                    "password": "p4ssword",
                    "email": f"{username}@example.com",
                    "adminRole": value,
                },
                skip_post=True,
            )
            rv, child = self._make_request(
                "getUser", {"username": username}, tag="user"
            )
            self.assertEqual(child.get("adminRole"), "false", value)

        # an unrecognized value is an error, not a silent demotion
        self._make_request(
            "createUser",
            {
                "username": "mallory",
                "password": "p4ssword",
                "email": "mallory@example.com",
                "adminRole": "maybe",
            },
            error=0,
        )
        self._make_request("getUser", {"username": "mallory"}, error=70)

        self._make_request("updateUser", {"username": "bob", "adminRole": "yes"})
        rv, child = self._make_request("getUser", {"username": "bob"}, tag="user")
        self.assertEqual(child.get("adminRole"), "true")

        self._make_request("updateUser", {"username": "bob", "adminRole": "off"})
        rv, child = self._make_request("getUser", {"username": "bob"}, tag="user")
        self.assertEqual(child.get("adminRole"), "false")

        self._make_request(
            "updateUser", {"username": "bob", "jukeboxRole": "sometimes"}, error=0
        )


class ExternalUserTestCase(ApiTestBase):
    """Changes to accounts owned by providers that don't allow them all."""

    __sections__ = {
        "plugins": {"auth": "local tests.auth.fakes tests.auth.writable"},
        "fake_auth": {"users": "dave:ext erin:Er1n"},
    }

    def setUp(self):
        super().setUp()
        users = self._app_layer.users
        users.add("dave", source="fake")
        users.add("erin", source="fake_rw")

    def test_create_user_source(self):
        args = {"username": "frank", "password": "Fr4nk"}

        # local by default
        self._make_request("createUser", args, skip_post=True)
        self.assertEqual(User.get(name="frank").source, "local")

        self.config.override(AuthSection, api_create_source="fake")
        rv = self._make_request("createUser", {**args, "username": "gina"}, error=50)
        self.assertIn(b"can't create users", rv.data)
        self.assertFalse(User.select().where(User.name == "gina").exists())

        self.config.override(AuthSection, api_create_source="gone")
        rv = self._make_request("createUser", {**args, "username": "gina"}, error=50)
        self.assertIn(b"isn't loaded", rv.data)

        self.config.override(AuthSection, api_create_source="")
        rv = self._make_request("createUser", {**args, "username": "gina"}, error=50)
        self.assertIn(b"disabled", rv.data)
        self.assertFalse(User.select().where(User.name == "gina").exists())

        self.config.override(AuthSection, api_create_source="fake_rw")
        self._make_request("createUser", {**args, "username": "gina"}, skip_post=True)
        self.assertEqual(User.get(name="gina").source, "fake_rw")
        self._make_request("ping", {"u": "gina", "p": "Fr4nk"})

    def test_change_password_refused(self):
        rv = self._make_request(
            "changePassword", {"username": "dave", "password": "new"}, error=50
        )
        self.assertIn(b"can't change passwords", rv.data)
        # Still works with the provider's password
        self._make_request("ping", {"u": "dave", "p": "ext"})

    def test_change_password_supported(self):
        self._make_request("changePassword", {"username": "erin", "password": "new"})
        self._make_request("ping", {"u": "erin", "p": "new"})

    def test_update_user_password_refused(self):
        # Refused as a whole: the role isn't granted either
        self._make_request(
            "updateUser",
            {"username": "dave", "password": "new", "adminRole": True},
            error=50,
        )
        self.assertFalse(User.get(name="dave").admin)

    def test_update_user_managed_mail(self):
        # Managed by a provider that can't change it
        self._make_request(
            "updateUser",
            {"username": "dave", "email": "dave@example.com", "jukeboxRole": True},
            error=50,
        )
        dave = User.get(name="dave")
        self.assertIsNone(dave.mail)
        self.assertFalse(dave.jukebox)

        # Managed by one that can
        self._make_request(
            "updateUser", {"username": "erin", "email": "erin@example.com"}
        )
        self.assertEqual(User.get(name="erin").mail, "erin@example.com")

    def test_provider_failure(self):
        with (
            patch.object(
                WritableFakeAuthProvider,
                "set_password",
                side_effect=AuthProviderError("Directory unreachable"),
            ),
            self.assertLogs("supysonic.api", "WARNING"),
        ):
            rv = self._make_request(
                "changePassword",
                {"username": "erin", "password": "new"},
                error=0,
                skip_post=True,
            )
        self.assertIn(b"Directory unreachable", rv.data)


if __name__ == "__main__":
    unittest.main()
