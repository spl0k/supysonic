# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2013-2026 Alban 'spl0k' Féron
#                    2017 Óscar García Amor
#
# Distributed under terms of the GNU AGPLv3 license.

import logging
import uuid

from peewee import IntegrityError

from ..auth.cache import AuthCache
from ..auth.local import LocalAuthProvider, dummy_password_check
from ..db.models import User
from ..db.proxy import db

logger = logging.getLogger(__name__)


class UserManager:
    """Accounts, and the routing of authentication to the providers owning them.

    :param providers: the loaded :class:`~supysonic.auth.AuthProvider` instances,
        in the order unknown names are submitted to them. The ``local`` provider
        is one of them, or local accounts are disabled.
    :param auto_provision: whether a name no account exists for gets one when a
        provider vouches for it.
    :param cache_ttl: seconds a successful authentication is remembered, sparing
        the provider the next ones. 0 disables it.
    :param negative_cache_ttl: seconds a failed authentication is remembered.
        0 disables it.
    """

    def __init__(
        self, providers, *, auto_provision=True, cache_ttl=0, negative_cache_ttl=0
    ):
        self.__providers = {p.name: p for p in providers}
        self.__auto_provision = auto_provision
        self.__cache = AuthCache(cache_ttl, negative_cache_ttl)

    def provider_for(self, user):
        """The loaded provider owning ``user``'s account, or ``None``."""

        return self.__providers.get(user.source)

    def get(self, uid):
        if isinstance(uid, uuid.UUID):
            pass
        elif isinstance(uid, str):
            uid = uuid.UUID(uid)
        else:
            raise TypeError("Invalid user id")

        return User[uid]

    def add(self, name, password, **kwargs):
        local = self.__local_provider()

        if User.select().where(User.name == name).exists():
            raise ValueError(f"User '{name}' exists")

        with db.atomic():
            user = User.create(name=name, source=local.name, **kwargs)
            local.store_password(user, password)

        self.__cache.invalidate(name)
        return user

    def delete(self, uid):
        user = self.get(uid)
        user.delete_instance(recursive=True)
        self.__cache.invalidate(user.name)

    def delete_by_name(self, name):
        user = User.get(name=name)
        user.delete_instance(recursive=True)
        self.__cache.invalidate(name)

    def try_auth(self, name, password):
        """Authenticate ``name`` with ``password``.

        An existing account is only ever checked by the provider owning it, so
        that a name can't be taken over through another provider. A name no
        account exists for is submitted to each provider in turn, and gets an
        account owned by the first one vouching for it, if auto-provisioning is
        enabled.

        Outcomes are remembered for a while, as configured: the same credentials
        are then answered without asking the provider again. A remembered
        success still requires the account to exist under that name.

        :returns: the authenticated :class:`~supysonic.db.models.User`, or
            ``None``.
        """

        if self.__cache.failure(name, password):
            return None

        user_id = self.__cache.success(name, password)
        if user_id is not None:
            user = User.get_or_none(id=user_id)
            if user is not None and user.name == name:
                return user

            # Deleted or renamed since
            self.__cache.forget(name, password)

        user = self.__authenticate(name, password)
        if user is not None:
            self.__cache.add_success(name, password, user.id)
        else:
            self.__cache.add_failure(name, password)

        return user

    def __authenticate(self, name, password):
        user = User.get_or_none(name=name)
        if user is not None:
            return self.__auth_existing(user, name, password)

        if self.__auto_provision and self.__providers:
            return self.__auth_unknown(name, password)

        dummy_password_check(password)
        return None

    def __auth_existing(self, user, name, password):
        provider = self.provider_for(user)
        if provider is None:
            logger.warning(
                "User %s belongs to auth provider %r, which isn't loaded",
                user.name,
                user.source,
            )
            dummy_password_check(password)
            return None

        identity = provider.authenticate(name, password)
        if identity is None:
            return None

        if identity.mail is not None and identity.mail != user.mail:
            user.mail = identity.mail
            user.save()

        return user

    def __auth_unknown(self, name, password):
        for provider in self.__providers.values():
            identity = provider.authenticate(name, password)
            if identity is None:
                continue

            if identity.name != name:
                logger.warning(
                    "Auth provider %r authenticated %s as %s, refusing the mismatch",
                    provider.name,
                    name,
                    identity.name,
                )
                return None

            return self.__provision(provider, identity)

        return None

    def __provision(self, provider, identity):
        try:
            with db.atomic():
                user = User.create(
                    name=identity.name, mail=identity.mail, source=provider.name
                )
        except IntegrityError:
            # Created concurrently, by another request authenticating the same
            # user. Only valid if it's owned by the same provider.
            user = User.get_or_none(name=identity.name)
            if user is None or user.source != provider.name:
                return None
        else:
            logger.info(
                "Created account %s for auth provider %r", user.name, provider.name
            )

        return user

    def change_password(self, uid, old_pass, new_pass):
        user = self.get(uid)
        local = self.__local_provider_of(user)
        if local.authenticate(user.name, old_pass) is None:
            raise ValueError("Wrong password")

        local.store_password(user, new_pass)
        self.__cache.invalidate(user.name)

    def change_password2(self, name_or_user, new_pass):
        if isinstance(name_or_user, User):
            user = name_or_user
        elif isinstance(name_or_user, str):
            user = User.get(name=name_or_user)
        else:
            raise TypeError("Requires a User instance or a user name (string)")

        self.__local_provider_of(user).store_password(user, new_pass)
        self.__cache.invalidate(user.name)

    def __local_provider(self):
        provider = self.__providers.get(LocalAuthProvider.name)
        if provider is None:
            raise ValueError("Local accounts are disabled")
        return provider

    def __local_provider_of(self, user):
        if user.source != LocalAuthProvider.name:
            raise ValueError(
                f"The password of '{user.name}' is managed by '{user.source}'"
            )
        return self.__local_provider()
