# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2026 Alban 'spl0k' Féron
#
# Distributed under terms of the GNU AGPLv3 license.

"""Recent authentication outcomes, remembered in memory."""

import hashlib
import hmac
import secrets
import threading
import time
from collections import OrderedDict


class _Store:
    """Entries expiring ``ttl`` seconds after being added, at most ``max_size``.

    The TTL being the same for every entry, insertion order is expiration order:
    the oldest entry is both the first to expire and the one evicted to make
    room.
    """

    def __init__(self, ttl, max_size, clock):
        self.__ttl = ttl
        self.__max_size = max_size
        self.__clock = clock
        self.__entries = OrderedDict()  # key -> (name, value, expiration)

    @property
    def enabled(self):
        return self.__ttl > 0 and self.__max_size > 0

    def get(self, key):
        entry = self.__entries.get(key)
        if entry is None:
            return None

        if entry[2] <= self.__clock():
            del self.__entries[key]
            return None

        return entry

    def put(self, key, name, value):
        now = self.__clock()
        self.__entries.pop(key, None)

        while self.__entries:
            oldest = next(iter(self.__entries.values()))
            if oldest[2] > now and len(self.__entries) < self.__max_size:
                break
            self.__entries.popitem(last=False)

        self.__entries[key] = (name, value, now + self.__ttl)

    def discard(self, key):
        self.__entries.pop(key, None)

    def discard_name(self, name):
        for key in [k for k, e in self.__entries.items() if e[0] == name]:
            del self.__entries[key]

    def __len__(self):
        return len(self.__entries)


class AuthCache:
    """Outcomes of recent authentications, so as not to ask a provider each time.

    Subsonic clients send the credentials along with every request, and a
    provider checking them against a remote directory would otherwise be asked
    for each of them. Successes and failures are kept in two separate stores,
    each with its own TTL and size bound, so that a flood of failed attempts
    can't push successes out. A TTL of 0 disables the matching store.

    Entries are keyed by an HMAC of the name and password, with a key drawn for
    each instance: no password is kept in memory, not even hashed in a way that
    could be checked against a guess outside this process.

    :param ttl: seconds a success is remembered.
    :param negative_ttl: seconds a failure is remembered.
    :param max_size: maximum number of entries of each store.
    :param clock: monotonic time source, for tests.
    """

    def __init__(self, ttl, negative_ttl, *, max_size=1024, clock=time.monotonic):
        self.__key = secrets.token_bytes(32)
        self.__lock = threading.Lock()
        self.__successes = _Store(ttl, max_size, clock)
        self.__failures = _Store(negative_ttl, max_size, clock)

    def __digest(self, name, password):
        name = name.encode()
        message = len(name).to_bytes(4, "big") + name + password.encode()
        return hmac.digest(self.__key, message, hashlib.sha256)

    def success(self, name, password):
        """The id of the user ``name`` and ``password`` recently authenticated.

        :returns: the user id, or ``None`` if no such success is remembered.
        """

        if not self.__successes.enabled:
            return None

        key = self.__digest(name, password)
        with self.__lock:
            entry = self.__successes.get(key)

        return entry[1] if entry is not None else None

    def failure(self, name, password):
        """Whether ``name`` and ``password`` were recently refused."""

        if not self.__failures.enabled:
            return False

        key = self.__digest(name, password)
        with self.__lock:
            return self.__failures.get(key) is not None

    def add_success(self, name, password, user_id):
        if not self.__successes.enabled:
            return

        key = self.__digest(name, password)
        with self.__lock:
            self.__failures.discard(key)
            self.__successes.put(key, name, user_id)

    def add_failure(self, name, password):
        if not self.__failures.enabled:
            return

        key = self.__digest(name, password)
        with self.__lock:
            self.__successes.discard(key)
            self.__failures.put(key, name, None)

    def forget(self, name, password):
        """Drop whatever is remembered about ``name`` and ``password``."""

        key = self.__digest(name, password)
        with self.__lock:
            self.__successes.discard(key)
            self.__failures.discard(key)

    def invalidate(self, name):
        """Drop whatever is remembered about ``name``, whatever the password."""

        with self.__lock:
            self.__successes.discard_name(name)
            self.__failures.discard_name(name)

    def __len__(self):
        with self.__lock:
            return len(self.__successes) + len(self.__failures)
