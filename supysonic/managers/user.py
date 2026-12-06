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
from ..auth.exceptions import AuthProviderCapabilityError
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

    @property
    def sources(self):
        """Names of the loaded providers, in configuration order."""

        return tuple(self.__providers)

    def can_change_password(self, user):
        """Whether the password of ``user`` can be changed through Supysonic."""

        provider = self.provider_for(user)
        return provider is not None and provider.can_set_password

    def can_rename(self, user):
        """Whether ``user`` can be renamed."""

        provider = self.provider_for(user)
        return provider is not None and provider.can_rename_user

    def can_change_mail(self, user):
        """Whether the email address of ``user`` can be changed.

        It can unless the provider owning the account manages it and can't
        change it. An account whose provider isn't loaded holds its own.
        """

        provider = self.provider_for(user)
        return (
            provider is None
            or "mail" not in provider.managed_fields
            or provider.can_set_mail
        )

    def get(self, uid):
        if isinstance(uid, uuid.UUID):
            pass
        elif isinstance(uid, str):
            uid = uuid.UUID(uid)
        else:
            raise TypeError("Invalid user id")

        return User[uid]

    def add(self, name, password=None, *, source=LocalAuthProvider.name, **kwargs):
        """Create an account owned by the provider called ``source``.

        With a password, the provider creates the matching credentials, which
        it has to support. Without one, the account is merely registered ahead
        of its first login, for credentials that already exist on the
        provider's side; this is pointless for local accounts, so refused.

        :raises ValueError: if the name is taken, or a local account is
            created without a password.
        :raises ~supysonic.auth.exceptions.AuthProviderError: if the provider
            isn't loaded, can't create users, or failed to.
        """

        provider = self.__providers.get(source)
        if provider is None:
            raise AuthProviderCapabilityError(f"Auth provider '{source}' isn't loaded")
        if not password and source == LocalAuthProvider.name:
            raise ValueError("A password is required")

        if User.select().where(User.name == name).exists():
            raise ValueError(f"User '{name}' exists")

        with db.atomic():
            user = User.create(name=name, source=source, **kwargs)
            if password:
                provider.create_user(user, password)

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
        """Change the password of the user ``uid``, who knows the current one.

        :raises ValueError: if ``old_pass`` is wrong.
        :raises ~supysonic.auth.exceptions.AuthProviderError: if the provider
            owning the account isn't loaded, can't change passwords, or failed
            to.
        """

        user = self.get(uid)
        provider = self.__owner(user)
        if not provider.can_set_password:
            # Checked first, to spare the provider a pointless authentication
            raise AuthProviderCapabilityError(
                f"Auth provider '{provider.name}' can't change passwords"
            )
        if provider.authenticate(user.name, old_pass) is None:
            raise ValueError("Wrong password")

        provider.set_password(user, new_pass)
        self.__cache.invalidate(user.name)

    def change_password2(self, name_or_user, new_pass):
        """Set the password of a user, without knowing the current one.

        :raises ~supysonic.auth.exceptions.AuthProviderError: if the provider
            owning the account isn't loaded, can't change passwords, or failed
            to.
        """

        if isinstance(name_or_user, User):
            user = name_or_user
        elif isinstance(name_or_user, str):
            user = User.get(name=name_or_user)
        else:
            raise TypeError("Requires a User instance or a user name (string)")

        self.__owner(user).set_password(user, new_pass)
        self.__cache.invalidate(user.name)

    def rename(self, user, new_name):
        """Rename ``user`` to ``new_name``.

        :raises ValueError: if the name is empty or taken.
        :raises ~supysonic.auth.exceptions.AuthProviderError: if the provider
            owning the account isn't loaded, can't follow renames, or failed to.
        """

        if not new_name:
            raise ValueError("The username is required")
        if new_name == user.name:
            return

        provider = self.__owner(user)
        if User.select().where(User.name == new_name, User.id != user.id).exists():
            raise ValueError("This name is already taken")

        old_name = user.name
        with db.atomic():
            provider.rename_user(user, new_name)
            user.name = new_name
            try:
                user.save()
            except Exception:
                user.name = old_name
                raise

        self.__cache.invalidate(old_name)
        self.__cache.invalidate(new_name)

    def set_mail(self, user, mail):
        """Set the email address of ``user``.

        If the provider owning the account manages it, the change goes through
        that provider first.

        :raises ~supysonic.auth.exceptions.AuthProviderError: if the provider
            manages it and can't change it, or failed to.
        """

        provider = self.provider_for(user)
        if provider is not None and "mail" in provider.managed_fields:
            provider.set_mail(user, mail)

        user.mail = mail
        user.save()

    def __owner(self, user):
        provider = self.provider_for(user)
        if provider is None:
            raise AuthProviderCapabilityError(
                f"The account of '{user.name}' belongs to auth provider "
                f"'{user.source}', which isn't loaded"
            )
        return provider
