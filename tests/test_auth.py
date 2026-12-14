import http.client
import json
import os
import tempfile
import threading
import unittest
from http.cookies import SimpleCookie

from riyali.server import create_server


class AuthApiTestCase(unittest.TestCase):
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
        conn.close()
        data = json.loads(raw) if raw and resp.getheader("Content-Type", "").startswith("application/json") else raw
        return resp.status, data, set_cookie

    def _extract_session_cookie(self, set_cookie_header):
        self.assertIsNotNone(set_cookie_header)
        cookie = SimpleCookie()
        cookie.load(set_cookie_header)
        self.assertIn("riyali_session", cookie)
        return f"riyali_session={cookie['riyali_session'].value}"

    def test_unauthenticated_me_returns_401(self):
        status, data, _ = self._request("GET", "/api/auth/me")
        self.assertEqual(status, 401)
        self.assertIn("error", data)

    def test_register_login_me_and_logout_flow(self):
        # Register
        status, data, set_cookie = self._request(
            "POST",
            "/api/auth/register",
            {"username": "ahmed", "password": "secret123"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(data["user"]["username"], "ahmed")
        self.assertIn("HttpOnly", set_cookie)
        cookie = self._extract_session_cookie(set_cookie)

        # Authenticated /api/auth/me
        status, data, _ = self._request("GET", "/api/auth/me", cookie=cookie)
        self.assertEqual(status, 200)
        self.assertEqual(data["user"]["username"], "ahmed")

        # Duplicate registration rejected
        status, _, _ = self._request(
            "POST",
            "/api/auth/register",
            {"username": "ahmed", "password": "otherpassword"},
        )
        self.assertEqual(status, 409)

        # Logout invalidates session
        status, data, _ = self._request("POST", "/api/auth/logout", cookie=cookie)
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])

        status, _, _ = self._request("GET", "/api/auth/me", cookie=cookie)
        self.assertEqual(status, 401)

        # Login with wrong password fails
        status, _, _ = self._request(
            "POST",
            "/api/auth/login",
            {"username": "ahmed", "password": "wrong"},
        )
        self.assertEqual(status, 401)

        # Login with correct password succeeds
        status, data, set_cookie = self._request(
            "POST",
            "/api/auth/login",
            {"username": "ahmed", "password": "secret123"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["user"]["username"], "ahmed")
        new_cookie = self._extract_session_cookie(set_cookie)
        status, data, _ = self._request("GET", "/api/auth/me", cookie=new_cookie)
        self.assertEqual(status, 200)
        self.assertEqual(data["user"]["username"], "ahmed")

    def test_change_password_requires_current_password(self):
        status, _, set_cookie = self._request(
            "POST",
            "/api/auth/register",
            {"username": "sara", "password": "oldpass123"},
        )
        self.assertEqual(status, 201)
        cookie = self._extract_session_cookie(set_cookie)

        # Wrong current password
        status, _, _ = self._request(
            "POST",
            "/api/auth/change-password",
            {"current_password": "wrong", "new_password": "newpass123"},
            cookie=cookie,
        )
        self.assertEqual(status, 400)

        # Correct current password
        status, data, _ = self._request(
            "POST",
            "/api/auth/change-password",
            {"current_password": "oldpass123", "new_password": "newpass123"},
            cookie=cookie,
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])

        # Old password no longer works
        status, _, _ = self._request(
            "POST",
            "/api/auth/login",
            {"username": "sara", "password": "oldpass123"},
        )
        self.assertEqual(status, 401)

        # New password works
        status, _, _ = self._request(
            "POST",
            "/api/auth/login",
            {"username": "sara", "password": "newpass123"},
        )
        self.assertEqual(status, 200)

    def test_user_isolation_and_initial_seed(self):
        # Register two users
        s1, d1, c1 = self._request(
            "POST", "/api/auth/register", {"username": "user1", "password": "pass1234"}
        )
        s2, d2, c2 = self._request(
            "POST", "/api/auth/register", {"username": "user2", "password": "pass1234"}
        )
        self.assertEqual(s1, 201)
        self.assertEqual(s2, 201)
        self.assertNotEqual(d1["user"]["id"], d2["user"]["id"])

        cookie1 = self._extract_session_cookie(c1)
        cookie2 = self._extract_session_cookie(c2)

        _, me1, _ = self._request("GET", "/api/auth/me", cookie=cookie1)
        _, me2, _ = self._request("GET", "/api/auth/me", cookie=cookie2)
        self.assertEqual(me1["user"]["username"], "user1")
        self.assertEqual(me2["user"]["username"], "user2")

    def test_serves_app_shell_and_logo(self):
        status, html, _ = self._request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn('dir="rtl"', html)
        self.assertIn("Markazi+Text", html)
        self.assertIn("ريالي", html)

        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", "/static/logo.png")
        resp = conn.getresponse()
        resp.read()
        conn.close()
        self.assertEqual(resp.status, 200)


if __name__ == "__main__":
    unittest.main()
