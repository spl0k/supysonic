# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2018-2026 Alban 'spl0k' Féron
#
# Distributed under terms of the GNU AGPLv3 license.

from flask import request
from werkzeug.exceptions import HTTPException

from ..app.flask import app_layer


class SubsonicAPIException(HTTPException):
    code = 400
    api_code = None
    message = None

    def get_response(self, environ=None, scope=None):
        rv = request.formatter.error(self.api_code, self.message)
        if app_layer.config.api.use_http_error_status:
            rv.status_code = self.code
        return rv

    def __str__(self):
        code = self.api_code if self.api_code is not None else "??"
        return f"{code}: {self.message}"


class GenericError(SubsonicAPIException):
    api_code = 0

    def __init__(self, message, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.message = message


class ServerError(GenericError):
    code = 500


class UnsupportedParameter(GenericError):
    def __init__(self, parameter, *args, **kwargs):
        message = f"Unsupported parameter '{parameter}'"
        super().__init__(message, *args, **kwargs)


class InvalidParameter(GenericError):
    def __init__(self, parameter, detail=None, *args, **kwargs):
        message = f"Invalid value for parameter '{parameter}'"
        if detail:
            message += f": {detail}"
        super().__init__(message, *args, **kwargs)


class MissingParameter(SubsonicAPIException):
    api_code = 10

    def __init__(self, parameter=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if parameter:
            self.message = f"A required parameter is missing: '{parameter}'."
        else:
            self.message = "A required parameter is missing."


class ClientMustUpgrade(SubsonicAPIException):
    api_code = 20
    message = "Incompatible Subsonic REST protocol version. Client must upgrade."


class ServerMustUpgrade(SubsonicAPIException):
    code = 501
    api_code = 30
    message = "Incompatible Subsonic REST protocol version. Server must upgrade."


class Unauthorized(SubsonicAPIException):
    code = 401
    api_code = 40
    message = "Wrong username or password."


class Forbidden(SubsonicAPIException):
    code = 403
    api_code = 50
    message = "User is not authorized for the given operation."

    def __init__(self, message=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if message is not None:
            self.message = message


class TrialExpired(SubsonicAPIException):
    code = 402
    api_code = 60
    message = (
        "The trial period for the Supysonic server is over."
        "But since it doesn't use any licensing you shouldn't be seeing this error ever."
        "So something went wrong or you got scammed."
    )


class NotFound(SubsonicAPIException):
    code = 404
    api_code = 70

    def __init__(self, entity, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.message = f"{entity} not found"


_converters = {}


def register_converter(exc_type, func):
    """Record func as the converter turning exc_type into a SubsonicAPIException."""
    _converters[exc_type] = func


def converter_for(exc):
    """Return the converter registered for exc's type, or None.

    Walks the MRO like Flask's own error handler lookup does.
    """
    for cls in type(exc).__mro__:
        converter = _converters.get(cls)
        if converter is not None:
            return converter
    return None


class AggregateException(SubsonicAPIException):
    def __init__(self, exceptions, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.exceptions = []
        for exc in exceptions:
            if not isinstance(exc, SubsonicAPIException):
                # Try to convert regular exceptions to SubsonicAPIExceptions
                converter = converter_for(exc)
                if converter:
                    exc = converter(exc)
                    assert isinstance(exc, SubsonicAPIException)
                else:
                    exc = GenericError(str(exc))
            self.exceptions.append(exc)

    def get_response(self, environ=None, scope=None):
        if len(self.exceptions) == 1:
            return self.exceptions[0].get_response()

        codes = {exc.api_code for exc in self.exceptions}
        errors = [
            {"code": exc.api_code, "message": exc.message} for exc in self.exceptions
        ]

        rv = request.formatter(
            "error",
            {"code": next(iter(codes)) if len(codes) == 1 else 0, "error": errors},
        )
        if app_layer.config.api.use_http_error_status:
            rv.status_code = self.code
        return rv
