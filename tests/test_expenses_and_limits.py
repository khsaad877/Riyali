import json
import os
import tempfile
import threading
import unittest
from datetime import date, timedelta
from http.client import HTTPConnection

from riyali.server import create_server


class ExpensesAndLimitsApiTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test.db")
        self.server = create_server(("127.0.0.1", 0), db_path=self.db_path)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmpdir.cleanup()

    def _request(self, method, path, body=None, cookie=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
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
        data = json.loads(raw) if raw else {}
        set_cookie = resp.getheader("Set-Cookie")
        conn.close()
        return resp.status, data, set_cookie

    def _register_and_cookie(self, username):
        status, _, set_cookie = self._request(
            "POST",
            "/api/auth/register",
            {"username": username, "password": "password123"},
        )
        self.assertEqual(status, 201)
        return set_cookie.split(";")[0]

    def test_daily_status_requires_auth(self):
        status, _, _ = self._request("GET", "/api/daily-status")
        self.assertEqual(status, 401)

    def test_create_expense_in_halalas_and_thresholds(self):
        cookie = self._register_and_cookie("fahad")

        # Initial status: 0 / 20000 halalas -> safe
        status, data, _ = self._request("GET", "/api/daily-status", cookie=cookie)
        self.assertEqual(status, 200)
        self.assertEqual(data["spent_today_halalas"], 0)
        self.assertEqual(data["daily_limit_halalas"], 20000)
        self.assertEqual(data["status"], "safe")
        self.assertTrue(len(data["categories"]) >= 1)
        cat_id = data["categories"][0]["id"]

        # Spend 160.00 SAR (16000 halalas) -> 80% -> near_limit
        s1, d1, _ = self._request(
            "POST",
            "/api/expenses",
            {
                "amount_halalas": 16000,
                "category_id": cat_id,
                "payment_method": "بطاقة",
            },
            cookie=cookie,
        )
        self.assertEqual(s1, 201)
        self.assertEqual(d1["expense"]["amount_halalas"], 16000)
        self.assertEqual(d1["expense"]["payment_method"], "بطاقة")

        _, status_80, _ = self._request("GET", "/api/daily-status", cookie=cookie)
        self.assertEqual(status_80["spent_today_halalas"], 16000)
        self.assertEqual(status_80["percentage"], 80.0)
        self.assertEqual(status_80["status"], "near_limit")
        self.assertEqual(len(status_80["today_expenses"]), 1)

        # Spend 40.50 SAR (4050 halalas) -> 20050 / 20000 -> exceeded
        s2, _, _ = self._request(
            "POST",
            "/api/expenses",
            {
                "amount_halalas": 4050,
                "category_id": cat_id,
                "payment_method": "كاش",
            },
            cookie=cookie,
        )
        self.assertEqual(s2, 201)

        _, status_100, _ = self._request("GET", "/api/daily-status", cookie=cookie)
        self.assertEqual(status_100["spent_today_halalas"], 20050)
        self.assertEqual(status_100["status"], "exceeded")
        self.assertEqual(len(status_100["today_expenses"]), 2)

    def test_effective_dated_daily_limit_preserves_history(self):
        cookie = self._register_and_cookie("sara")
        today = date.today().isoformat()
        yesterday = (date.today() - timedelta(days=1)).isoformat()

        # Yesterday's limit should be initial 20000
        _, prev_before, _ = self._request(
            "GET", f"/api/daily-status?date={yesterday}", cookie=cookie
        )
        self.assertEqual(prev_before["daily_limit_halalas"], 20000)

        # Update today's limit to 350.00 SAR (35000 halalas)
        s_put, d_put, _ = self._request(
            "PUT",
            "/api/daily-limit",
            {"daily_limit_halalas": 35000},
            cookie=cookie,
        )
        self.assertEqual(s_put, 200)
        self.assertEqual(d_put["daily_limit"]["daily_limit_halalas"], 35000)
        self.assertEqual(d_put["daily_limit"]["effective_date"], today)

        # Today has new limit 35000, yesterday still has 20000
        _, today_after, _ = self._request("GET", "/api/daily-status", cookie=cookie)
        self.assertEqual(today_after["daily_limit_halalas"], 35000)

        _, prev_after, _ = self._request(
            "GET", f"/api/daily-status?date={yesterday}", cookie=cookie
        )
        self.assertEqual(prev_after["daily_limit_halalas"], 20000)

    def test_validation_and_user_isolation(self):
        c1 = self._register_and_cookie("user1")
        c2 = self._register_and_cookie("user2")

        _, d1, _ = self._request("GET", "/api/daily-status", cookie=c1)
        user1_cat = d1["categories"][0]["id"]

        # User 2 cannot use User 1's category_id
        s_iso, _, _ = self._request(
            "POST",
            "/api/expenses",
            {
                "amount_halalas": 1000,
                "category_id": user1_cat,
                "payment_method": "تحويل",
            },
            cookie=c2,
        )
        self.assertEqual(s_iso, 400)

        # Invalid payment method
        _, d2, _ = self._request("GET", "/api/daily-status", cookie=c2)
        user2_cat = d2["categories"][0]["id"]
        s_pm, _, _ = self._request(
            "POST",
            "/api/expenses",
            {
                "amount_halalas": 1000,
                "category_id": user2_cat,
                "payment_method": "شيك",
            },
            cookie=c2,
        )
        self.assertEqual(s_pm, 400)

        # Non-positive amount
        s_amt, _, _ = self._request(
            "POST",
            "/api/expenses",
            {
                "amount_halalas": 0,
                "category_id": user2_cat,
                "payment_method": "كاش",
            },
            cookie=c2,
        )
        self.assertEqual(s_amt, 400)


if __name__ == "__main__":
    unittest.main()
