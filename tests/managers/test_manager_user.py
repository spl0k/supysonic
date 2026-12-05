# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2017-2026 Alban 'spl0k' Féron
#                    2017 Óscar García Amor
#
# Distributed under terms of the GNU AGPLv3 license.

import unittest
import uuid
from unittest.mock import patch

from supysonic.auth import Identity, local as local_auth
from supysonic.auth.local import LocalAuthProvider, LocalCredentials
from supysonic.config import Config
from supysonic.db.connection import init_database
from supysonic.db.models import (
    Album,
    Artist,
    ClientPrefs,
    Folder,
    Playlist,
    Track,
    User,
)
from supysonic.managers.user import UserManager

from ..auth.fakes import FakeAuthProvider
from ..testbase import get_test_db_uri, teardown_test_db


class UserManagerTestCase(unittest.TestCase):
    def setUp(self):
        # Create an empty sqlite database in memory (or the configured test DB)
        uri, self.__tmp = get_test_db_uri(memory=True)
        init_database(uri)

        self._manager = UserManager([LocalAuthProvider(Config())])

    def tearDown(self):
        teardown_test_db(self.__tmp)

    def create_data(self):
        # Create some users
        alice = self._manager.add("alice", "ALICE", admin=True)
        self.assertIsInstance(alice, User)
        self.assertTrue(alice.admin)

        bob = self._manager.add("bob", "BOB")
        self.assertIsInstance(bob, User)
        self.assertFalse(bob.admin)

        self.assertIsInstance(self._manager.add("charlie", "CHARLIE"), User)

        folder = Folder.create(name="Root", path="tests/assets", root=True)
        artist = Artist.create(name="Artist")
        album = Album.create(name="Album", artist=artist)
        track = Track.create(
            title="Track",
            disc=1,
            number=1,
            duration=1,
            artist=artist,
            album=album,
            path="tests/assets/empty",
            folder=folder,
            root_folder=folder,
            bitrate=320,
            last_modification=0,
        )

        playlist = Playlist.create(name="Playlist", user=User.get(name="alice"))
        playlist.add(track)

    def test_legacy_password_hash(self):
        func = local_auth._legacy_password_hash
        self.assertEqual(
            func("password", "salt"),
            "59b3e8d637cf97edbe2384cf59cb7453dfe30789#salt",
        )
        self.assertEqual(
            func("pass-word", "pepper"),
            "d68c95a91ed7773aa57c7c044d2309a5bf1da2e7#pepper",
        )
        self.assertEqual(
            func("éèàïô", "ABC+"), "b639ba5217b89c906019d89d5816b407d8730898#ABC+"
        )

    def test_separator_in_salt(self):
        # The salt is the unbounded remainder of the stored value, so it may
        # hold the separator itself
        stored = local_auth._legacy_password_hash("password", "a#b#c")
        self.assertTrue(local_auth._compare_password(stored, "password"))
        self.assertFalse(local_auth._compare_password(stored, "wrong"))

    def test_auth_upgrades_legacy_hash(self):
        stored = local_auth._legacy_password_hash("password", "salt")
        user = User.create(name="user")
        LocalCredentials.create(user=user, password=stored)

        def stored_hash():
            return LocalCredentials[user].password

        # Wrong password: no auth, hash left alone
        self.assertIsNone(self._manager.try_auth("user", "wrong"))
        self.assertEqual(stored_hash(), stored)

        # Good password: authenticated and hash upgraded
        self.assertEqual(self._manager.try_auth("user", "password"), user)
        upgraded = stored_hash()
        self.assertNotEqual(upgraded, stored)
        self.assertNotIn("#", upgraded)

        # The upgraded hash still authenticates, and isn't rewritten again
        self.assertEqual(self._manager.try_auth("user", "password"), user)
        self.assertEqual(stored_hash(), upgraded)
        self.assertIsNone(self._manager.try_auth("user", "wrong"))

    def test_credentials_go_with_the_account(self):
        user = self._manager.add("user", "password")
        self.assertTrue(
            LocalCredentials.select().where(LocalCredentials.user == user).exists()
        )

        self._manager.delete(user.id)
        self.assertEqual(LocalCredentials.select().count(), 0)

    def test_local_disabled(self):
        self._manager.add("alice", "ALICE")
        manager = UserManager([])

        with self.assertLogs("supysonic.managers.user", "WARNING"):
            self.assertIsNone(manager.try_auth("alice", "ALICE"))
        self.assertRaises(ValueError, manager.add, "bob", "BOB")
        self.assertRaises(ValueError, manager.change_password2, "alice", "new")

    def test_get_user(self):
        self.create_data()

        # Get existing users
        for name in ["alice", "bob", "charlie"]:
            user = User.get(name=name)
            self.assertEqual(self._manager.get(user.id), user)

        # Get with invalid UUID
        self.assertRaises(ValueError, self._manager.get, "invalid-uuid")
        self.assertRaises(TypeError, self._manager.get, 0xFEE1BAD)

        # Non-existent user
        self.assertRaises(User.DoesNotExist, self._manager.get, uuid.uuid4())

    def test_add_user(self):
        self.create_data()
        self.assertEqual(User.select().count(), 3)

        # Create duplicate
        self.assertRaises(ValueError, self._manager.add, "alice", "Alic3", admin=True)

    def test_delete_user(self):
        self.create_data()

        # Delete invalid UUID
        self.assertRaises(ValueError, self._manager.delete, "invalid-uuid")
        self.assertRaises(TypeError, self._manager.delete, 0xFEE1B4D)
        self.assertEqual(User.select().count(), 3)

        # Delete non-existent user
        self.assertRaises(User.DoesNotExist, self._manager.delete, uuid.uuid4())
        self.assertEqual(User.select().count(), 3)

        # Delete existing users
        for name in ["alice", "bob", "charlie"]:
            user = User.get(name=name)
            ClientPrefs.create(user=user, client_name="tests")  # test for FK handling
            self._manager.delete(user.id)
            self.assertRaises(User.DoesNotExist, User.__getitem__, user.id)
        self.assertEqual(User.select().count(), 0)

    def test_delete_by_name(self):
        self.create_data()

        # Delete existing users
        for name in ["alice", "bob", "charlie"]:
            user = User.get(name=name)
            ClientPrefs.create(user=user, client_name="tests")  # test for FK handling
            self._manager.delete_by_name(name)
            self.assertFalse(User.select().where(User.name == name).exists())

        # Delete non-existent user
        self.assertRaises(User.DoesNotExist, self._manager.delete_by_name, "null")

    def test_try_auth(self):
        self.create_data()

        # Test authentication
        for name in ["alice", "bob", "charlie"]:
            user = User.get(name=name)
            authed = self._manager.try_auth(name, name.upper())
            self.assertEqual(authed, user)

        # Wrong password
        self.assertIsNone(self._manager.try_auth("alice", "bad"))
        self.assertIsNone(self._manager.try_auth("alice", "alice"))

        # Non-existent user
        self.assertIsNone(self._manager.try_auth("null", "null"))

    def test_change_password(self):
        self.create_data()

        # With existing users
        for name in ["alice", "bob", "charlie"]:
            user = User.get(name=name)
            # Good password
            self._manager.change_password(user.id, name.upper(), "newpass")
            self.assertEqual(self._manager.try_auth(name, "newpass"), user)
            # Old password
            self.assertEqual(self._manager.try_auth(name, name.upper()), None)
            # Wrong password
            self.assertRaises(
                ValueError, self._manager.change_password, user.id, "badpass", "newpass"
            )

        # Ensure we still got the same number of users
        self.assertEqual(User.select().count(), 3)

        # With invalid UUID
        self.assertRaises(
            ValueError,
            self._manager.change_password,
            "invalid-uuid",
            "oldpass",
            "newpass",
        )

        # Non-existent user
        self.assertRaises(
            User.DoesNotExist,
            self._manager.change_password,
            uuid.uuid4(),
            "oldpass",
            "newpass",
        )

    def test_change_password2(self):
        self.create_data()

        self.assertRaises(
            TypeError, self._manager.change_password2, uuid.uuid4(), "pass"
        )

        # With existing users
        for name in ["alice", "bob", "charlie"]:
            self._manager.change_password2(name, "newpass")
            user = User.get(name=name)
            self.assertEqual(self._manager.try_auth(name, "newpass"), user)
            self.assertEqual(self._manager.try_auth(name, name.upper()), None)

            # test passing the user directly
            self._manager.change_password2(user, "NEWPASS")
            self.assertEqual(self._manager.try_auth(name, "NEWPASS"), user)

        # Non-existent user
        self.assertRaises(
            User.DoesNotExist, self._manager.change_password2, "null", "newpass"
        )


class AuthRoutingTestCase(unittest.TestCase):
    """How authentication is routed between the local and an external provider."""

    def setUp(self):
        uri, self.__tmp = get_test_db_uri(memory=True)
        init_database(uri)

        config = Config({"fake_auth": {"users": "alice:ext dave:ext:dave@example.com"}})
        self.local = LocalAuthProvider(config)
        self.fake = FakeAuthProvider(config)
        self.manager = UserManager([self.local, self.fake])
        self.manager.add("alice", "Alic3", admin=True)

    def tearDown(self):
        teardown_test_db(self.__tmp)

    def test_existing_account_only_asks_its_owner(self):
        # alice exists in both, but her account is local: the external password
        # must not open it
        self.assertIsNone(self.manager.try_auth("alice", "ext"))
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.manager.try_auth("alice", "Alic3").name, "alice")
        self.assertEqual(self.fake.calls, [])

    def test_provisioning(self):
        user = self.manager.try_auth("dave", "ext")
        self.assertIsNotNone(user)
        self.assertEqual(user.source, "fake")
        self.assertEqual(user.mail, "dave@example.com")
        self.assertFalse(user.admin)
        self.assertIs(self.manager.provider_for(user), self.fake)

        # No local credentials were created for it
        self.assertFalse(
            LocalCredentials.select().where(LocalCredentials.user == user).exists()
        )

        # Logs in again with the same account, through the same provider only
        self.assertEqual(self.manager.try_auth("dave", "ext"), user)
        self.assertEqual(User.select().where(User.name == "dave").count(), 1)
        self.assertIsNone(self.manager.try_auth("dave", "wrong"))

    def test_provisioning_disabled(self):
        manager = UserManager([self.local, self.fake], auto_provision=False)
        self.assertIsNone(manager.try_auth("dave", "ext"))
        self.assertEqual(self.fake.calls, [])
        self.assertFalse(User.select().where(User.name == "dave").exists())

    def test_unknown_everywhere(self):
        self.assertIsNone(self.manager.try_auth("nobody", "ext"))
        self.assertFalse(User.select().where(User.name == "nobody").exists())

    def test_mail_updated_on_login(self):
        user = self.manager.try_auth("dave", "ext")
        user.mail = "old@example.com"
        user.save()

        self.manager.try_auth("dave", "ext")
        self.assertEqual(User[user.id].mail, "dave@example.com")

    def test_mail_kept_when_not_provided(self):
        User.create(name="erin", mail="erin@example.com", source="fake")
        self.fake.users["erin"] = ("ext", None)

        self.assertIsNotNone(self.manager.try_auth("erin", "ext"))
        self.assertEqual(User.get(name="erin").mail, "erin@example.com")

    def test_owner_not_loaded(self):
        self.manager.try_auth("dave", "ext")
        manager = UserManager([self.local])

        with self.assertLogs("supysonic.managers.user", "WARNING"):
            self.assertIsNone(manager.try_auth("dave", "ext"))

    def test_name_mismatch_refused(self):
        with (
            patch.object(self.fake, "authenticate", return_value=Identity("Dave")),
            self.assertLogs("supysonic.managers.user", "WARNING"),
        ):
            self.assertIsNone(self.manager.try_auth("dave", "ext"))
        self.assertEqual(User.select().count(), 1)

    def test_provisioning_race(self):
        # The account got created by a concurrent request between the lookup and
        # the creation
        real_get_or_none = User.get_or_none
        calls = []

        def get_or_none(*args, **kwargs):
            if not calls:
                calls.append(True)
                User.create(name="dave", source="fake")
                return None
            return real_get_or_none(*args, **kwargs)

        with patch.object(User, "get_or_none", side_effect=get_or_none):
            user = self.manager.try_auth("dave", "ext")
        self.assertEqual(user.name, "dave")
        self.assertEqual(User.select().where(User.name == "dave").count(), 1)

    def test_provisioning_race_other_owner(self):
        real_get_or_none = User.get_or_none
        calls = []

        def get_or_none(*args, **kwargs):
            if not calls:
                calls.append(True)
                User.create(name="dave", source="local")
                return None
            return real_get_or_none(*args, **kwargs)

        with patch.object(User, "get_or_none", side_effect=get_or_none):
            self.assertIsNone(self.manager.try_auth("dave", "ext"))

    def test_password_change_refused_for_external_account(self):
        user = self.manager.try_auth("dave", "ext")
        self.assertRaises(ValueError, self.manager.change_password2, user, "new")
        self.assertRaises(
            ValueError, self.manager.change_password, user.id, "ext", "new"
        )


class AuthCacheTestCase(unittest.TestCase):
    """How remembered outcomes spare the providers, and when they're dropped."""

    def setUp(self):
        uri, self.__tmp = get_test_db_uri(memory=True)
        init_database(uri)

        config = Config({"fake_auth": {"users": "dave:ext"}})
        self.local = LocalAuthProvider(config)
        self.fake = FakeAuthProvider(config)
        self.manager = UserManager(
            [self.local, self.fake], cache_ttl=300, negative_cache_ttl=30
        )
        self.alice = self.manager.add("alice", "Alic3", admin=True)

    def tearDown(self):
        teardown_test_db(self.__tmp)

    def test_success_spares_the_provider(self):
        user = self.manager.try_auth("dave", "ext")
        self.assertEqual(self.fake.calls, ["dave"])
        self.assertEqual(self.manager.try_auth("dave", "ext"), user)
        self.assertEqual(self.fake.calls, ["dave"])

    def test_failure_spares_the_provider(self):
        self.assertIsNone(self.manager.try_auth("dave", "wrong"))
        self.assertIsNone(self.manager.try_auth("dave", "wrong"))
        self.assertEqual(self.fake.calls, ["dave"])

        # Another password is checked
        self.assertIsNotNone(self.manager.try_auth("dave", "ext"))
        self.assertEqual(self.fake.calls, ["dave", "dave"])

    def test_success_returns_fresh_account(self):
        self.manager.try_auth("alice", "Alic3")
        User.update(admin=False).where(User.id == self.alice.id).execute()
        self.assertFalse(self.manager.try_auth("alice", "Alic3").admin)

    def test_disabled_by_default(self):
        manager = UserManager([self.local, self.fake])
        manager.try_auth("dave", "ext")
        manager.try_auth("dave", "ext")
        self.assertEqual(self.fake.calls, ["dave", "dave"])

    def test_change_password(self):
        self.assertIsNotNone(self.manager.try_auth("alice", "Alic3"))
        self.assertIsNone(self.manager.try_auth("alice", "new"))
        self.manager.change_password(self.alice.id, "Alic3", "new")
        self.assertIsNone(self.manager.try_auth("alice", "Alic3"))
        self.assertIsNotNone(self.manager.try_auth("alice", "new"))

    def test_change_password2(self):
        self.assertIsNotNone(self.manager.try_auth("alice", "Alic3"))
        self.assertIsNone(self.manager.try_auth("alice", "new"))
        self.manager.change_password2("alice", "new")
        self.assertIsNone(self.manager.try_auth("alice", "Alic3"))
        self.assertIsNotNone(self.manager.try_auth("alice", "new"))

    def test_delete(self):
        self.manager.try_auth("alice", "Alic3")
        self.manager.delete(self.alice.id)
        self.assertIsNone(self.manager.try_auth("alice", "Alic3"))

    def test_delete_by_name(self):
        self.manager.try_auth("alice", "Alic3")
        self.manager.delete_by_name("alice")
        self.assertIsNone(self.manager.try_auth("alice", "Alic3"))

    def test_deleted_elsewhere(self):
        # By another process, which can't invalidate this one's cache
        self.manager.try_auth("alice", "Alic3")
        self.alice.delete_instance(recursive=True)
        self.assertIsNone(self.manager.try_auth("alice", "Alic3"))

    def test_renamed_elsewhere(self):
        self.manager.try_auth("alice", "Alic3")
        User.update(name="alicia").where(User.id == self.alice.id).execute()
        self.assertIsNone(self.manager.try_auth("alice", "Alic3"))
        self.assertEqual(self.manager.try_auth("alicia", "Alic3"), self.alice)

    def test_add_forgets_earlier_failures(self):
        self.assertIsNone(self.manager.try_auth("bob", "B0b"))
        self.manager.add("bob", "B0b")
        self.assertIsNotNone(self.manager.try_auth("bob", "B0b"))


if __name__ == "__main__":
    unittest.main()
