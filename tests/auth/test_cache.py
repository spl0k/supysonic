# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2026 Alban 'spl0k' Féron
#
# Distributed under terms of the GNU AGPLv3 license.

import unittest
import uuid

from supysonic.auth.cache import AuthCache


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class AuthCacheTestCase(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.uid = uuid.uuid4()

    def make(self, ttl=300, negative_ttl=30, **kwargs):
        return AuthCache(ttl, negative_ttl, clock=self.clock, **kwargs)

    def test_miss(self):
        cache = self.make()
        self.assertIsNone(cache.success("alice", "Alic3"))
        self.assertFalse(cache.failure("alice", "Alic3"))

    def test_success(self):
        cache = self.make()
        cache.add_success("alice", "Alic3", self.uid)
        self.assertEqual(cache.success("alice", "Alic3"), self.uid)
        self.assertFalse(cache.failure("alice", "Alic3"))

        # Keyed by both
        self.assertIsNone(cache.success("alice", "other"))
        self.assertIsNone(cache.success("bob", "Alic3"))

        self.clock.now += 299
        self.assertEqual(cache.success("alice", "Alic3"), self.uid)
        self.clock.now += 1
        self.assertIsNone(cache.success("alice", "Alic3"))
        self.assertEqual(len(cache), 0)

    def test_failure(self):
        cache = self.make()
        cache.add_failure("alice", "wrong")
        self.assertTrue(cache.failure("alice", "wrong"))
        self.assertIsNone(cache.success("alice", "wrong"))

        # A corrected password isn't blocked
        self.assertFalse(cache.failure("alice", "Alic3"))

        self.clock.now += 30
        self.assertFalse(cache.failure("alice", "wrong"))

    def test_outcomes_replace_each_other(self):
        cache = self.make()
        cache.add_failure("alice", "Alic3")
        cache.add_success("alice", "Alic3", self.uid)
        self.assertFalse(cache.failure("alice", "Alic3"))
        cache.add_failure("alice", "Alic3")
        self.assertIsNone(cache.success("alice", "Alic3"))
        self.assertEqual(len(cache), 1)

    def test_no_ambiguity_between_name_and_password(self):
        cache = self.make()
        cache.add_success("ab", "c", self.uid)
        self.assertIsNone(cache.success("a", "bc"))

    def test_disabled(self):
        cache = self.make(ttl=0, negative_ttl=0)
        cache.add_success("alice", "Alic3", self.uid)
        cache.add_failure("alice", "wrong")
        self.assertIsNone(cache.success("alice", "Alic3"))
        self.assertFalse(cache.failure("alice", "wrong"))
        self.assertEqual(len(cache), 0)

    def test_disabled_separately(self):
        cache = self.make(negative_ttl=0)
        cache.add_success("alice", "Alic3", self.uid)
        cache.add_failure("alice", "wrong")
        self.assertEqual(cache.success("alice", "Alic3"), self.uid)
        self.assertFalse(cache.failure("alice", "wrong"))

    def test_bounded(self):
        cache = self.make(max_size=2)
        cache.add_success("a", "1", 1)
        self.clock.now += 1
        cache.add_success("b", "2", 2)
        self.clock.now += 1
        cache.add_success("c", "3", 3)
        # The oldest went away
        self.assertIsNone(cache.success("a", "1"))
        self.assertEqual(cache.success("b", "2"), 2)
        self.assertEqual(cache.success("c", "3"), 3)

    def test_failures_dont_evict_successes(self):
        cache = self.make(max_size=2)
        cache.add_success("alice", "Alic3", self.uid)
        for i in range(100):
            cache.add_failure("alice", str(i))
        self.assertEqual(cache.success("alice", "Alic3"), self.uid)
        self.assertEqual(len(cache), 3)

    def test_expired_entries_purged_on_add(self):
        cache = self.make()
        cache.add_success("a", "1", 1)
        cache.add_failure("a", "x")
        self.clock.now += 300
        cache.add_success("b", "2", 2)
        cache.add_failure("b", "y")
        self.assertEqual(len(cache), 2)

    def test_forget(self):
        cache = self.make()
        cache.add_success("alice", "Alic3", self.uid)
        cache.add_success("alice", "other", self.uid)
        cache.forget("alice", "Alic3")
        self.assertIsNone(cache.success("alice", "Alic3"))
        self.assertEqual(cache.success("alice", "other"), self.uid)

    def test_invalidate(self):
        cache = self.make()
        cache.add_success("alice", "Alic3", self.uid)
        cache.add_failure("alice", "wrong")
        cache.add_success("bob", "B0b", 2)
        cache.add_failure("bob", "wrong")
        cache.invalidate("alice")
        self.assertIsNone(cache.success("alice", "Alic3"))
        self.assertFalse(cache.failure("alice", "wrong"))
        self.assertEqual(cache.success("bob", "B0b"), 2)
        self.assertTrue(cache.failure("bob", "wrong"))

    def test_no_password_kept(self):
        cache = self.make()
        cache.add_success("alice", "SuperSecretPassword", self.uid)
        cache.add_failure("alice", "AnotherSecretPassword")

        for store in (cache._AuthCache__successes, cache._AuthCache__failures):
            entries = store._Store__entries
            self.assertEqual(len(entries), 1)
            for key in entries:
                self.assertEqual(len(key), 32)  # SHA-256 digest
            self.assertNotIn("SecretPassword", repr(entries))
            self.assertNotIn(b"SecretPassword", b"".join(entries))


if __name__ == "__main__":
    unittest.main()
