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
from .exceptions import AuthProviderImportError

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

    Every user has a local account, which playlists, stars and preferences are
    attached to. A provider only tells whether some credentials are valid, and
    for whom. The account remembers which provider owns it, and only that one is
    ever asked to authenticate it. Names nobody owns yet are submitted to each
    provider in turn, and the first one vouching for the name gets an account
    created for it, if the configuration allows it.

    Subclasses are self-contained: they own their configuration section and the
    models holding whatever they need to persist.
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
        ``config.section(TheirSection)``.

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
