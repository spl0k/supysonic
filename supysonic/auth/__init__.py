# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2026 Alban 'spl0k' Féron
#
# Distributed under terms of the GNU AGPLv3 license.

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..db.proxy import db
from ..extensions import load_extensions
from .exceptions import AuthProviderCapabilityError, AuthProviderImportError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Identity:
    """Who a provider vouches for, once it has checked their credentials.

    Any field but the name may be left to ``None``, meaning the provider doesn't
    manage it: the value held by the local account is then kept as is.
    """

    name: str
    mail: str | None = None


class AuthProvider(ABC):
    """A source of user credentials.

    Subclasses are self-contained: they own their configuration section and the
    models holding whatever they need to persist. The methods changing accounts
    are optional: their base implementations raise
    :class:`~.exceptions.AuthProviderCapabilityError`.
    """

    name = None
    """Identifier of the provider, stored along every account it owns.

    It must therefore be unique among the loaded providers, and never change:
    accounts owned by a name no loaded provider answers to can't log in.
    Not the name to list in the configuration file, which is the module path.
    """

    models = ()
    """Models holding this provider's own data, if any.

    Their tables are created on startup if they're missing. Each should
    reference :class:`~supysonic.db.models.User` with a foreign key, so that its
    rows go away with the account if it ever gets deleted.
    """

    @abstractmethod
    def __init__(self, config):
        """Build the provider off the whole ``config``.

        Subclasses read their own section out of it, with
        ``config.section(TheirSection)``: see :doc:`configuration`.

        :param config: whole :class:`~supysonic.config.Config` instance.
        """

    @property
    @abstractmethod
    def configured(self):
        """Whether the provider was given what it needs to be usable.

        One saying no isn't loaded at all. A provider needing no configuration
        simply says yes.
        """

    @abstractmethod
    def authenticate(self, name, password):
        """Check the credentials of the user called ``name``.

        Wrong credentials aren't an error, and neither is a directory that can't
        be reached: both are reasons to return ``None``, logging at most.
        Raising would turn a login attempt into a server error.

        :param name: User name, as typed by the user.
        :param password: Password, as typed by the user. May be empty.
        :returns: an :class:`Identity` whose name is ``name``, or ``None``.
        """

    managed_fields = ()
    """Account fields the provider is the reference for, such as ``("mail",)``.

    Changes to them go through the matching method, :meth:`set_mail`.
    """

    def set_password(self, user, password):
        """Set the password of ``user``, an account owned by this provider.

        When users change their own password, :meth:`authenticate` has checked
        the current one first.

        :param user: the :class:`~supysonic.db.models.User` account.
        :param password: the new password, never empty.
        :raises ~.exceptions.AuthProviderError: if the change couldn't be made.
        """

        raise AuthProviderCapabilityError(
            f"Auth provider {self.name!r} can't change passwords"
        )

    def create_user(self, user, password):
        """Create the credentials of ``user``, an account just created.

        Called within the transaction creating the account, which is rolled
        back if this raises.

        :param user: the :class:`~supysonic.db.models.User` account, already
            saved, owned by this provider.
        :param password: the password, never empty.
        :raises ~.exceptions.AuthProviderError: if the credentials couldn't be
            created.
        """

        raise AuthProviderCapabilityError(
            f"Auth provider {self.name!r} can't create users"
        )

    def set_mail(self, user, mail):
        """Set the email address of ``user``, an account owned by this provider.

        Only called if ``"mail"`` is one of the :attr:`managed_fields`: the
        local account is updated afterwards.

        :param user: the :class:`~supysonic.db.models.User` account.
        :param mail: the new address, or ``None`` to clear it.
        :raises ~.exceptions.AuthProviderError: if the change couldn't be made.
        """

        raise AuthProviderCapabilityError(
            f"Auth provider {self.name!r} can't change email addresses"
        )

    def rename_user(self, user, new_name):
        """Follow the rename of ``user`` to ``new_name``.

        Overriding it, even doing nothing, is what allows renames.

        Called within the transaction renaming the account, which is rolled back
        if this raises, while ``user.name`` is still the old name. A change the
        provider made on its side isn't undone if the account then fails to be
        saved.

        :param user: the :class:`~supysonic.db.models.User` account.
        :param new_name: the name it's about to be given.
        :raises ~.exceptions.AuthProviderError: if the rename can't be followed.
        """

        raise AuthProviderCapabilityError(
            f"Auth provider {self.name!r} can't rename users"
        )

    def __overrides(self, method):
        return getattr(type(self), method) is not getattr(AuthProvider, method)

    @property
    def can_set_password(self):
        """Whether :meth:`set_password` is supported."""

        return self.__overrides("set_password")

    @property
    def can_create_user(self):
        """Whether :meth:`create_user` is supported."""

        return self.__overrides("create_user")

    @property
    def can_set_mail(self):
        """Whether :meth:`set_mail` is supported."""

        return self.__overrides("set_mail")

    @property
    def can_rename_user(self):
        """Whether :meth:`rename_user` is supported."""

        return self.__overrides("rename_user")

    def create_tables(self):
        """Create the tables backing :attr:`models` if they're missing."""

        if self.models:
            db.create_tables(self.models, safe=True)


def load_auth_providers(config):
    """Build the providers listed by the ``[plugins] auth`` config option.

    A listed provider that isn't properly configured is left out, with a
    warning, as if it hadn't been listed at all. The loaded providers must each
    have a :attr:`~AuthProvider.name` of their own, since it's what accounts
    refer to them by.
    """

    providers = load_extensions(
        config.plugins.auth,
        config,
        logger=logger,
        package=__name__,
        attribute="PROVIDER",
        base=AuthProvider,
        error=AuthProviderImportError,
        kind="auth provider",
    )

    names = set()
    for provider in providers:
        if not provider.name:
            raise AuthProviderImportError(
                f"Auth provider {type(provider).__qualname__} has no name"
            )
        if len(provider.name) > 32:
            raise AuthProviderImportError(
                f"Auth provider name {provider.name!r} is longer than 32 characters"
            )
        if provider.name in names:
            raise AuthProviderImportError(
                f"Several auth providers are named {provider.name!r}"
            )
        names.add(provider.name)

    return providers
