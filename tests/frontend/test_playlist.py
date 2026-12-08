# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2017-2026 Alban 'spl0k' Féron
#
# Distributed under terms of the GNU AGPLv3 license.

import unittest
import uuid

from supysonic.db import Album, Artist, Folder, Playlist, Track, User

from .frontendtestbase import FrontendTestBase


class PlaylistTestCase(FrontendTestBase):
    def setUp(self):
        super().setUp()

        folder = Folder.create(name="Root", path="tests/assets", root=True)
        artist = Artist.create(name="Artist!")
        album = Album.create(name="Album!", artist=artist)

        track = Track.create(
            path="tests/assets/23bytes",
            title="23bytes",
            artist=artist,
            album=album,
            folder=folder,
            root_folder=folder,
            duration=2,
            disc=1,
            number=1,
            bitrate=320,
            last_modification=0,
        )

        playlist = Playlist.create(name="Playlist!", user=User.get(name="alice"))
        for _ in range(4):
            playlist.add(track)
        playlist.save()

        self.playlistid = playlist.id

    def test_index(self):
        self._login("alice", "Alic3")
        rv = self.client.get("/playlist")
        self.assertIn("My playlists", rv.data)
        # alice owns the seeded playlist, so it shows up in her listing
        self.assertIn("Playlist!", rv.data)

    def test_details(self):
        self._login("alice", "Alic3")
        rv = self.client.get("/playlist/string", follow_redirects=True)
        self.assertIn("Invalid", rv.data)
        rv = self.client.get("/playlist/" + str(uuid.uuid4()), follow_redirects=True)
        self.assertIn("Unknown", rv.data)
        rv = self.client.get("/playlist/" + str(self.playlistid))
        self.assertIn("Playlist!", rv.data)
        self.assertIn("23bytes", rv.data)
        self.assertIn("Artist!", rv.data)
        self.assertIn("Album!", rv.data)

    def test_details_access(self):
        # bob may not see alice's private playlist, through the page or the export
        self._login("bob", "B0b")
        for path in ("", "/export"):
            rv = self.client.get(
                "/playlist/" + str(self.playlistid) + path, follow_redirects=True
            )
            self.assertIn("Unknown", rv.data)
            self.assertNotIn("23bytes", rv.data)
        self._logout()

        # once it is public, bob may see it
        playlist = Playlist[self.playlistid]
        playlist.public = True
        playlist.save()
        self._login("bob", "B0b")
        rv = self.client.get("/playlist/" + str(self.playlistid))
        self.assertIn("23bytes", rv.data)
        rv = self.client.get("/playlist/" + str(self.playlistid) + "/export")
        self.assertEqual(rv.status_code, 200)
        self._logout()

        # an admin may see another user's private playlist
        private = Playlist.create(name="Bob's private", user=User.get(name="bob"))
        self._login("alice", "Alic3")
        rv = self.client.get("/playlist/" + str(private.id))
        self.assertIn("Bob&#39;s private", rv.data)

    def test_update(self):
        self._login("bob", "B0b")
        rv = self.client.post("/playlist/string", follow_redirects=True)
        self.assertIn("Invalid", rv.data)
        rv = self.client.post("/playlist/" + str(uuid.uuid4()), follow_redirects=True)
        self.assertIn("Unknown", rv.data)
        # alice's playlist is private, so bob does not even get to see it
        rv = self.client.post(
            "/playlist/" + str(self.playlistid), follow_redirects=True
        )
        self.assertNotIn("updated", rv.data)
        self.assertIn("Unknown", rv.data)
        # a public playlist is visible to bob but still not editable
        Playlist.update(public=True).where(Playlist.id == self.playlistid).execute()
        rv = self.client.post(
            "/playlist/" + str(self.playlistid),
            data={"name": "abc"},
            follow_redirects=True,
        )
        self.assertNotIn("updated", rv.data)
        self.assertIn("not allowed", rv.data)
        self.assertEqual(Playlist[self.playlistid].name, "Playlist!")
        Playlist.update(public=False).where(Playlist.id == self.playlistid).execute()
        self._logout()

        self._login("alice", "Alic3")
        rv = self.client.post(
            "/playlist/" + str(self.playlistid), follow_redirects=True
        )
        self.assertNotIn("updated", rv.data)
        self.assertIn("Missing", rv.data)
        self.assertEqual(Playlist[self.playlistid].name, "Playlist!")

        rv = self.client.post(
            "/playlist/" + str(self.playlistid),
            data={"name": "abc", "public": True},
            follow_redirects=True,
        )
        self.assertIn("updated", rv.data)
        self.assertNotIn("not allowed", rv.data)
        playlist = Playlist[self.playlistid]
        self.assertEqual(playlist.name, "abc")
        self.assertTrue(playlist.public)

        for value, expected in (("true", True), ("on", True), ("off", False)):
            self.client.post(
                "/playlist/" + str(self.playlistid),
                data={"name": "abc", "public": value},
                follow_redirects=True,
            )
            self.assertEqual(Playlist[self.playlistid].public, expected, value)

        # an omitted checkbox means unchecked
        self.client.post(
            "/playlist/" + str(self.playlistid),
            data={"name": "abc", "public": "on"},
            follow_redirects=True,
        )
        self.client.post(
            "/playlist/" + str(self.playlistid),
            data={"name": "abc"},
            follow_redirects=True,
        )
        self.assertFalse(Playlist[self.playlistid].public)

    def test_delete(self):
        self._login("bob", "B0b")
        rv = self.client.post("/playlist/del/string", follow_redirects=True)
        self.assertIn("Invalid", rv.data)
        rv = self.client.post(
            "/playlist/del/" + str(uuid.uuid4()), follow_redirects=True
        )
        self.assertIn("Unknown", rv.data)
        rv = self.client.post(
            "/playlist/del/" + str(self.playlistid), follow_redirects=True
        )
        self.assertIn("Unknown", rv.data)
        self.assertEqual(Playlist.select().count(), 1)
        Playlist.update(public=True).where(Playlist.id == self.playlistid).execute()
        rv = self.client.post(
            "/playlist/del/" + str(self.playlistid), follow_redirects=True
        )
        self.assertIn("not allowed", rv.data)
        self.assertEqual(Playlist.select().count(), 1)
        self._logout()

        self._login("alice", "Alic3")
        rv = self.client.post(
            "/playlist/del/" + str(self.playlistid), follow_redirects=True
        )
        self.assertIn("deleted", rv.data)
        self.assertEqual(Playlist.select().count(), 0)


if __name__ == "__main__":
    unittest.main()
