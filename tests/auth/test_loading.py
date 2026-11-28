# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2026 Alban 'spl0k' Féron
#
# Distributed under terms of the GNU AGPLv3 license.

import unittest
from unittest.mock import patch

from supysonic.auth import AuthProvider, load_auth_providers
from supysonic.auth.exceptions import AuthProviderImportError
from supysonic.auth.local import LocalAuthProvider
from supysonic.config import Config

from . import fakes
from .fakes import FakeAuthProvider

FAKE = fakes.__name__


def _config(*providers):
    return Config(
        {
            "plugins": {"auth": " ".join(providers)},
            "fake_auth": {"users": "alice:secret"},
        }
    )


class LoadingTestCase(unittest.TestCase):
    def test_default_is_local(self):
        (provider,) = load_auth_providers(Config())

        self.assertIsInstance(provider, LocalAuthProvider)
        self.assertEqual(provider.name, "local")

    def test_nothing_configured(self):
        # Local accounts can be disabled
        self.assertEqual(load_auth_providers(_config()), [])

    def test_order_is_kept(self):
        providers = load_auth_providers(_config(FAKE, "local"))

        self.assertIsInstance(providers[0], FakeAuthProvider)
        self.assertIsInstance(providers[0], AuthProvider)
        self.assertEqual([p.name for p in providers], ["fake", "local"])

    def test_unknown_module(self):
        with self.assertRaises(AuthProviderImportError) as cm:
            load_auth_providers(_config("tests.auth.nosuchthing"))

        self.assertIn("nosuchthing", str(cm.exception))

    def test_duplicate_name(self):
        with self.assertRaises(AuthProviderImportError) as cm:
            load_auth_providers(_config(FAKE, FAKE))

        self.assertIn("'fake'", str(cm.exception))

    def test_missing_name(self):
        with patch.object(FakeAuthProvider, "name", None):
            with self.assertRaises(AuthProviderImportError) as cm:
                load_auth_providers(_config(FAKE))

        self.assertIn("no name", str(cm.exception))

    def test_name_too_long(self):
        # It has to fit in User.source
        with patch.object(FakeAuthProvider, "name", "x" * 33):
            with self.assertRaises(AuthProviderImportError):
                load_auth_providers(_config(FAKE))

    def test_unconfigured_is_skipped(self):
        config = Config({"plugins": {"auth": f"local {FAKE}"}})
        with self.assertLogs("supysonic.auth", "WARNING") as logs:
            providers = load_auth_providers(config)

        self.assertEqual([p.name for p in providers], ["local"])
        self.assertIn(FAKE, logs.output[0])


if __name__ == "__main__":
    unittest.main()
