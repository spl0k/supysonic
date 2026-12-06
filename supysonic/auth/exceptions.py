# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2026 Alban 'spl0k' Féron
#
# Distributed under terms of the GNU AGPLv3 license.


"""Errors raised about an auth provider."""


class AuthProviderError(Exception):
    """Base class for auth provider related errors.

    Raised as is by a provider failing to carry out a change it supports. Its
    message is shown to whoever asked for the change.
    """


class AuthProviderImportError(AuthProviderError):
    """A configured auth provider couldn't be imported and loaded."""


class AuthProviderCapabilityError(AuthProviderError):
    """An account can't be changed that way.

    Its provider doesn't support the change, or isn't loaded.
    """
