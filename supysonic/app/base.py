# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2026 Alban 'spl0k' Féron
#
# Distributed under terms of the GNU AGPLv3 license.


from ..auth import load_auth_providers
from ..daemon.client import DaemonClient
from ..db.connection import init_database, release_database
from ..managers.folder import FolderManager
from ..managers.user import UserManager
from ..secret import get_secret_key


class SupysonicBaseAppLayer:
    def __init__(self, config):
        self._config = config

        init_database(config.base.database_uri)

        self._daemon = DaemonClient(config.daemon.socket, get_secret_key("daemon_key"))

        self._auth_providers = load_auth_providers(config)
        for provider in self._auth_providers:
            provider.create_tables()

        self._users = UserManager(
            self._auth_providers,
            auto_provision=config.auth.auto_provision,
            cache_ttl=config.auth.cache_ttl,
            negative_cache_ttl=config.auth.negative_cache_ttl,
        )
        self._folders = FolderManager(self._daemon)

    config = property(lambda self: self._config)
    daemon = property(lambda self: self._daemon)
    users = property(lambda self: self._users)
    folders = property(lambda self: self._folders)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        release_database()
