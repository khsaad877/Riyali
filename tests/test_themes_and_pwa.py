import http.client
import json
import os
import tempfile
import threading
import unittest
from http.cookies import SimpleCookie

from riyali.server import create_server


class ThemesAndPwaApiTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_riyali.db")
        self.server = create_server(("127.0.0.1", 0), db_path=self.db_path)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmpdir.cleanup()

    def _request(self, method, path, body=None, cookie=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8")
        set_cookie = resp.getheader("Set-Cookie")
        content_type = resp.getheader("Content-Type", "")
        conn.close()
        data = json.loads(raw) if raw and "json" in content_type else raw
        return resp.status, data, set_cookie, content_type

    def _register_and_cookie(self, username, password="secret123"):
        status, data, set_cookie, _ = self._request(
            "POST",
            "/api/auth/register",
            {"username": username, "password": password},
        )
        self.assertEqual(status, 201)
        cookie = SimpleCookie()
        cookie.load(set_cookie)
        return f"riyali_session={cookie['riyali_session'].value}", data["user"]

    def test_default_preferences_and_update_persists_across_relogin(self):
        cookie, user = self._register_and_cookie("sara")
        self.assertEqual(user["theme"], "rajhi")
        self.assertIs(user["dark_mode"], False)

        status, me_data, _, _ = self._request("GET", "/api/auth/me", cookie=cookie)
        self.assertEqual(status, 200)
        self.assertEqual(me_data["user"]["theme"], "rajhi")
        self.assertIs(me_data["user"]["dark_mode"], False)

        for valid_theme in ("500", "100", "50", "10", "5", "rajhi"):
            status, pref_data, _, _ = self._request(
                "PUT",
                "/api/preferences",
                {"theme": valid_theme, "dark_mode": True},
                cookie=cookie,
            )
            self.assertEqual(status, 200)
            self.assertEqual(pref_data["user"]["theme"], valid_theme)
            self.assertIs(pref_data["user"]["dark_mode"], True)

        # Update to 500 + dark_mode=True, then logout & login again
        self._request(
            "PUT",
            "/api/preferences",
            {"theme": "500", "dark_mode": True},
            cookie=cookie,
        )
        self._request("POST", "/api/auth/logout", cookie=cookie)

        status, login_data, set_cookie, _ = self._request(
            "POST",
            "/api/auth/login",
            {"username": "sara", "password": "secret123"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(login_data["user"]["theme"], "500")
        self.assertIs(login_data["user"]["dark_mode"], True)

        cookie2 = SimpleCookie()
        cookie2.load(set_cookie)
        new_cookie = f"riyali_session={cookie2['riyali_session'].value}"
        status, me2, _, _ = self._request("GET", "/api/auth/me", cookie=new_cookie)
        self.assertEqual(status, 200)
        self.assertEqual(me2["user"]["theme"], "500")
        self.assertIs(me2["user"]["dark_mode"], True)

    def test_preferences_validation_and_user_isolation(self):
        status, _, _, _ = self._request(
            "PUT", "/api/preferences", {"theme": "500", "dark_mode": True}
        )
        self.assertEqual(status, 401)

        cookie_a, _ = self._register_and_cookie("user_a")
        cookie_b, _ = self._register_and_cookie("user_b")

        status, _, _, _ = self._request(
            "PUT",
            "/api/preferences",
            {"theme": "invalid_theme", "dark_mode": False},
            cookie=cookie_a,
        )
        self.assertEqual(status, 400)

        status, _, _, _ = self._request(
            "PUT",
            "/api/preferences",
            {"theme": "100", "dark_mode": "yes"},
            cookie=cookie_a,
        )
        self.assertEqual(status, 400)

        self._request(
            "PUT",
            "/api/preferences",
            {"theme": "100", "dark_mode": True},
            cookie=cookie_a,
        )

        # User B still has defaults
        status, me_b, _, _ = self._request("GET", "/api/auth/me", cookie=cookie_b)
        self.assertEqual(status, 200)
        self.assertEqual(me_b["user"]["theme"], "rajhi")
        self.assertIs(me_b["user"]["dark_mode"], False)

    def test_serves_pwa_manifest_and_service_worker(self):
        status, manifest, _, content_type = self._request(
            "GET", "/static/manifest.webmanifest"
        )
        self.assertEqual(status, 200)
        self.assertIn("json", content_type)
        self.assertEqual(manifest["theme_color"], "#221BFB")
        self.assertEqual(manifest["dir"], "rtl")
        self.assertEqual(manifest["lang"], "ar")
        self.assertTrue(
            any(icon.get("src") == "/static/logo.png" for icon in manifest.get("icons", []))
        )

        status, sw_body, _, sw_ct = self._request("GET", "/static/sw.js")
        self.assertEqual(status, 200)
        self.assertIn("javascript", sw_ct)
        self.assertIn("self.addEventListener", sw_body)
