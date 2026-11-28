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


PROVIDER = FakeAuthProvider
