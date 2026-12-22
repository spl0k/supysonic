# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2017-2026 Alban 'spl0k' Féron
#                    2017 Óscar García Amor
#
# Distributed under terms of the GNU AGPLv3 license.

import base64
import unittest
import uuid
from xml.etree import ElementTree

import flask.json

from supysonic.api._exceptions import GenericError
from supysonic.api._helpers import get_entity_id
from supysonic.config import ApiSection
from supysonic.db import Folder

from ..testbase import TestBase
from ..utils import hexlify


class ApiSetupTestCase(TestBase):
    __with_api__ = True

    def setUp(self):
        super().setUp()
        self._patch_client()

    def __basic_auth_get(self, username, password):
        hashed = base64.b64encode(f"{username}:{password}".encode())
        headers = {"Authorization": "Basic " + hashed.decode("utf-8")}
        return self.client.get(
            "/rest/ping.view", headers=headers, query_string={"c": "tests"}
        )

    def __query_params_auth_get(self, username, password):
        return self.client.get(
            "/rest/ping.view", query_string={"c": "tests", "u": username, "p": password}
        )

    def __query_params_auth_enc_get(self, username, password):
        return self.__query_params_auth_get(username, "enc:" + hexlify(password))

    def __form_auth_post(self, username, password):
        return self.client.post(
            "/rest/ping.view", data={"c": "tests", "u": username, "p": password}
        )

    def __form_auth_enc_post(self, username, password):
        return self.__form_auth_post(username, "enc:" + hexlify(password))

    def __failed_login(self):
        return self.assertLogs("supysonic.api._blueprint", level="ERROR")

    def __test_auth(self, method):
        # non-existent user
        with self.__failed_login():
            rv = method("null", "null")
        self.assertEqual(rv.status_code, 200)
        self.assertIn('status="failed"', rv.data)
        self.assertIn('code="40"', rv.data)

        # user request with bad password
        with self.__failed_login():
            rv = method("alice", "wrong password")
        self.assertEqual(rv.status_code, 200)
        self.assertIn('status="failed"', rv.data)
        self.assertIn('code="40"', rv.data)

        # user request
        rv = method("alice", "Alic3")
        self.assertEqual(rv.status_code, 200)
        self.assertIn('status="ok"', rv.data)

    def test_auth_basic(self):
        # No auth info
        rv = self.client.get("/rest/ping.view?c=tests")
        self.assertEqual(rv.status_code, 200)
        self.assertIn('status="failed"', rv.data)
        self.assertIn('code="10"', rv.data)

        self.__test_auth(self.__basic_auth_get)

        # Shouldn't accept 'enc:' passwords
        with self.__failed_login():
            rv = self.__basic_auth_get("alice", "enc:" + hexlify("Alic3"))
        self.assertEqual(rv.status_code, 200)
        self.assertIn('status="failed"', rv.data)
        self.assertIn('code="40"', rv.data)

    def test_auth_query_params(self):
        self.__test_auth(self.__query_params_auth_get)
        self.__test_auth(self.__query_params_auth_enc_get)

    def test_auth_post(self):
        self.__test_auth(self.__form_auth_post)
        self.__test_auth(self.__form_auth_enc_post)

    def test_required_client(self):
        rv = self.client.get(
            "/rest/ping.view", query_string={"u": "alice", "p": "Alic3"}
        )
        self.assertIn('status="failed"', rv.data)
        self.assertIn('code="10"', rv.data)

        rv = self.client.get(
            "/rest/ping.view", query_string={"u": "alice", "p": "Alic3", "c": "tests"}
        )
        self.assertIn('status="ok"', rv.data)

    def test_http_error_status(self):
        # Errors answer 200 by default, the other tests here cover that. With
        # [api] use_http_error_status on, the exception's HTTP status is sent
        # too, the Subsonic error code in the body staying the same.
        self.config.override(ApiSection, use_http_error_status=True)

        # Wrong password: Unauthorized, api code 40
        with self.__failed_login():
            rv = self.__query_params_auth_get("alice", "wrong password")
        self.assertEqual(rv.status_code, 401)
        self.assertIn('status="failed"', rv.data)
        self.assertIn('code="40"', rv.data)

        args = {"u": "alice", "p": "Alic3", "c": "tests"}

        # Missing parameter: bad request, api code 10
        rv = self.client.get("/rest/getMusicDirectory.view", query_string=args)
        self.assertEqual(rv.status_code, 400)
        self.assertIn('status="failed"', rv.data)
        self.assertIn('code="10"', rv.data)

        # Non-admin on an admin-only endpoint: Forbidden, api code 50
        rv = self.client.get(
            "/rest/getUsers.view", query_string={**args, "u": "bob", "p": "B0b"}
        )
        self.assertEqual(rv.status_code, 403)
        self.assertIn('status="failed"', rv.data)
        self.assertIn('code="50"', rv.data)

        # Unknown entity: NotFound, api code 70
        rv = self.client.get(
            "/rest/getMusicDirectory.view", query_string={**args, "id": 1234}
        )
        self.assertEqual(rv.status_code, 404)
        self.assertIn('status="failed"', rv.data)
        self.assertIn('code="70"', rv.data)

        # Successful requests are unaffected
        rv = self.client.get("/rest/ping.view", query_string=args)
        self.assertEqual(rv.status_code, 200)
        self.assertIn('status="ok"', rv.data)

    def test_get_entity_id_folder_with_uuid(self):
        # Folder ids are integers; handing a UUID is an invalid ID.
        self.assertRaises(GenericError, get_entity_id, Folder, uuid.uuid4())
        self.assertRaises(GenericError, get_entity_id, Folder, "not-an-int")

    def test_format(self):
        args = {"u": "alice", "p": "Alic3", "c": "tests"}
        rv = self.client.get("/rest/getLicense.view", query_string=args)
        self.assertEqual(rv.status_code, 200)
        self.assertTrue(rv.mimetype.endswith("/xml"))  # application/xml or text/xml
        self.assertIn('status="ok"', rv.data)
        xml = ElementTree.fromstring(rv.data)
        self.assertIsNotNone(xml.find("./{http://subsonic.org/restapi}license"))

        args.update({"f": "json"})
        rv = self.client.get("/rest/getLicense.view", query_string=args)
        self.assertEqual(rv.status_code, 200)
        self.assertEqual(rv.mimetype, "application/json")
        json = flask.json.loads(rv.data)
        self.assertIn("subsonic-response", json)
        self.assertEqual(json["subsonic-response"]["status"], "ok")
        self.assertIn("license", json["subsonic-response"])

        args.update({"f": "jsonp"})
        rv = self.client.get("/rest/getLicense.view", query_string=args)
        self.assertEqual(rv.mimetype, "application/json")
        json = flask.json.loads(rv.data)
        self.assertIn("subsonic-response", json)
        self.assertEqual(json["subsonic-response"]["status"], "failed")
        self.assertEqual(json["subsonic-response"]["error"]["code"], 10)

        args.update({"callback": "dummy_cb"})
        rv = self.client.get("/rest/getLicense.view", query_string=args)
        self.assertEqual(rv.status_code, 200)
        self.assertEqual(rv.mimetype, "application/javascript")
        self.assertTrue(rv.data.startswith("dummy_cb({"))
        self.assertTrue(rv.data.endswith("})"))
        json = flask.json.loads(rv.data[9:-1])
        self.assertIn("subsonic-response", json)
        self.assertEqual(json["subsonic-response"]["status"], "ok")
        self.assertIn("license", json["subsonic-response"])

    def __assert_invalid_callback_rejected(self, rv):
        self.assertEqual(rv.status_code, 200)
        self.assertEqual(rv.mimetype, "application/json")
        self.assertNotIn("alert(", rv.data)
        json = flask.json.loads(rv.data)
        self.assertEqual(json["subsonic-response"]["status"], "failed")
        self.assertEqual(json["subsonic-response"]["error"]["code"], 10)

    def test_jsonp_invalid_callback_unauthenticated(self):
        # GHSA-559f-83cg-34cx: the formatter is set up before authentication, so the
        # callback was reflected even for bad credentials.
        with self.__failed_login():
            rv = self.client.get(
                "/rest/ping.view",
                query_string={
                    "f": "jsonp",
                    "callback": "alert(document.domain)//",
                    "u": "x",
                    "p": "y",
                    "c": "test",
                },
            )
        self.__assert_invalid_callback_rejected(rv)

    def test_jsonp_invalid_callback_authenticated(self):
        rv = self.client.get(
            "/rest/ping.view",
            query_string={
                "f": "jsonp",
                "callback": "alert(document.domain)//",
                "u": "alice",
                "p": "Alic3",
                "c": "tests",
            },
        )
        self.__assert_invalid_callback_rejected(rv)

    def test_jsonp_nosniff(self):
        args = {"f": "jsonp", "u": "alice", "p": "Alic3", "c": "tests"}
        for callback in ("dummy_cb", "alert(1)//"):
            with self.subTest(callback=callback):
                rv = self.client.get(
                    "/rest/ping.view", query_string={**args, "callback": callback}
                )
                self.assertEqual(rv.headers.get("X-Content-Type-Options"), "nosniff")

    def test_not_implemented(self):
        # Access to not implemented/unknown endpoint
        rv = self.client.get(
            "/rest/unknown", query_string={"u": "alice", "p": "Alic3", "c": "tests"}
        )
        self.assertEqual(rv.status_code, 404)
        self.assertIn('status="failed"', rv.data)
        self.assertIn('code="0"', rv.data)

        rv = self.client.post(
            "/rest/unknown", data={"u": "alice", "p": "Alic3", "c": "tests"}
        )
        self.assertEqual(rv.status_code, 404)
        self.assertIn('status="failed"', rv.data)
        self.assertIn('code="0"', rv.data)

        rv = self.client.get(
            "/rest/getVideos.view",
            query_string={"u": "alice", "p": "Alic3", "c": "tests"},
        )
        self.assertEqual(rv.status_code, 200)
        self.assertIn('status="failed"', rv.data)
        self.assertIn('code="0"', rv.data)

        rv = self.client.post(
            "/rest/getVideos.view", data={"u": "alice", "p": "Alic3", "c": "tests"}
        )
        self.assertEqual(rv.status_code, 200)
        self.assertIn('status="failed"', rv.data)
        self.assertIn('code="0"', rv.data)


if __name__ == "__main__":
    unittest.main()
