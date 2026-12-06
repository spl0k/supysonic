# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2013-2026 Alban 'spl0k' Féron
#                    2017 Óscar García Amor
#
# Distributed under terms of the GNU AGPLv3 license.

"""Accounts whose password is stored by Supysonic itself."""

import hashlib
import hmac
import logging
import random
import string

from peewee import CharField, ForeignKeyField
from werkzeug.security import check_password_hash, generate_password_hash

from ..db.models import User
from ..db.proxy import Model
from . import AuthProvider, Identity

_PASSWORD_SEPARATOR = "#"

logger = logging.getLogger(__name__)


def _generate_random_string(length):
    return "".join(random.choice(string.printable.strip()) for _ in range(length))


_DUMMY_HASH = generate_password_hash(_generate_random_string(20))


def dummy_password_check(password):
    """Spend the time a password check would.

    For when there's no hash to check ``password`` against, so that the answer
    doesn't come faster for an unknown user, which would allow to enumerate
    users through timing attacks.
    """

    check_password_hash(_DUMMY_HASH, password)


def _legacy_password_hash(password, salt=None):
    if salt is None:
        salt = _generate_random_string(6)
    digest = hashlib.sha1(salt.encode() + password.encode()).hexdigest()
    return f"{digest}{_PASSWORD_SEPARATOR}{salt}"


def _compare_password(stored, password):
    if _PASSWORD_SEPARATOR in stored:
        salt = stored.partition(_PASSWORD_SEPARATOR)[2]
        return hmac.compare_digest(_legacy_password_hash(password, salt), stored)
    return check_password_hash(stored, password)


class LocalCredentials(Model):
    """The password hash of an account owned by the ``local`` provider."""

    user = ForeignKeyField(User, primary_key=True, backref="+")
    password = CharField(256)


class LocalAuthProvider(AuthProvider):
    """Passwords hashed and stored in Supysonic's own database."""

    name = "local"

    # The table is part of the core schema, nothing to create
    models = ()

    def __init__(self, config):
        pass

    @property
    def configured(self):
        return True

    def authenticate(self, name, password):
        credentials = (
            LocalCredentials.select(LocalCredentials, User)
            .join(User)
            .where(User.name == name)
            .get_or_none()
        )
        if credentials is None:
            dummy_password_check(password)
            return None

        if not _compare_password(credentials.password, password):
            return None

        # Upgrade hash if needed
        if _PASSWORD_SEPARATOR in credentials.password:
            credentials.password = generate_password_hash(password)
            credentials.save()
            logger.info("Upgraded password hash for user %s", credentials.user.name)

        return Identity(credentials.user.name)

    def set_password(self, user, password):
        hashed = generate_password_hash(password)
        updated = (
            LocalCredentials.update(password=hashed)
            .where(LocalCredentials.user == user)
            .execute()
        )
        if not updated:
            LocalCredentials.create(user=user, password=hashed)

    def create_user(self, user, password):
        LocalCredentials.create(user=user, password=generate_password_hash(password))

    def rename_user(self, user, new_name):
        pass  # Credentials are attached to the account, not to its name


PROVIDER = LocalAuthProvider
