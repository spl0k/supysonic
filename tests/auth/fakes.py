# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2026 Alban 'spl0k' Féron
#
# Distributed under terms of the GNU AGPLv3 license.

"""An auth provider standing in for an external directory in tests.

Listed as ``tests.auth.fakes`` in ``[plugins] auth``. Its users come from the
``[fake_auth] users`` option, a list of ``name:password`` or
``name:password:mail`` words.
"""

from supysonic.auth import AuthProvider, Identity
from supysonic.config import Option, Section
from supysonic.parsers import parse_words


class FakeAuthSection(Section, section="fake_auth"):
    users = Option((), parse_words)


class FakeAuthProvider(AuthProvider):
    name = "fake"
    # The reference for email addresses, which it can't change
    managed_fields = ("mail",)

    def __init__(self, config):
        self.users = {}
        for word in config.section(FakeAuthSection).users:
            name, password, mail = (word.split(":", 2) + [None])[:3]
            self.users[name] = (password, mail)
        self.calls = []

    @property
    def configured(self):
        return bool(self.users)

    def authenticate(self, name, password):
        self.calls.append(name)
        if name not in self.users or self.users[name][0] != password:
            return None
        return Identity(name, self.users[name][1])


class WritableFakeAuthProvider(FakeAuthProvider):
    """A fake directory Supysonic can write to.

    Listed as ``tests.auth.writable``. Reads the same option as
    :class:`FakeAuthProvider`, but keeps its own copy of the users.
    """

    name = "fake_rw"
    # Inherits managed_fields: the reference for email addresses, which it can
    # change

    def set_password(self, user, password):
        self.users[user.name] = (password, self.users[user.name][1])

    def set_mail(self, user, mail):
        self.users[user.name] = (self.users[user.name][0], mail)

    def create_user(self, user, password):
        self.users[user.name] = (password, user.mail)

    def rename_user(self, user, new_name):
        self.users[new_name] = self.users.pop(user.name)


PROVIDER = FakeAuthProvider
