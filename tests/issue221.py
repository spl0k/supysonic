# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2021-2026 Alban 'spl0k' Féron
#
# Distributed under terms of the GNU AGPLv3 license.

import unittest

from supysonic.db.connection import init_database
from supysonic.db.models import Album, Artist, Folder, Track, User
from supysonic.db.serialization import SerializationContext

from .testbase import get_test_db_uri, teardown_test_db


class Issue221TestCase(unittest.TestCase):
    def setUp(self):
        uri, self.__tmp = get_test_db_uri(memory=True)
        init_database(uri)
        root = Folder.create(root=True, name="Folder", path="tests")
        artist = Artist.create(name="Artist")
        album = Album.create(artist=artist, name="Album")

        for i in range(3):
            Track.create(
                title=f"Track {i}",
                album=album,
                artist=artist,
                disc=1,
                number=i + 1,
                duration=3,
                has_art=False,
                bitrate=64,
                path=f"tests/track{i}",
                last_modification=2,
                root_folder=root,
                folder=root,
                genre="Genre",
            )

        User.create(name="user")

    def tearDown(self):
        teardown_test_db(self.__tmp)

    def test_issue(self):
        album = Album.get()
        ctx = SerializationContext(User.get())
        ctx.add_albums([album])
        data = album.as_subsonic_album(ctx)
        self.assertIn("genre", data)
        self.assertEqual(data["genre"], "Genre")


if __name__ == "__main__":
    unittest.main()
