import http.client
import json
import os
import tempfile
import threading
import unittest
from datetime import date, timedelta

from riyali.server import create_server


class SummariesPastDaysApiTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_riyali.db")
        self.server = create_server(("127.0.0.1", 0), db_path=self.db_path)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temp_dir.cleanup()

    def _request(self, method, path, body=None, cookie=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Content-Type": "application/json"}
        if cookie:
            headers["Cookie"] = cookie
        payload = json.dumps(body) if body is not None else None
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8")
        data = json.loads(raw) if raw else {}
        set_cookie = resp.getheader("Set-Cookie")
        conn.close()
        return resp.status, data, set_cookie

    def _register_and_cookie(self, username, password="Password123!"):
        status, _, set_cookie = self._request(
            "POST",
            "/api/auth/register",
            {"username": username, "password": password},
        )
        self.assertEqual(status, 201)
        return set_cookie.split(";", 1)[0]

    def test_summaries_active_day_average_and_breakdowns(self):
        cookie = self._register_and_cookie("fahad")
        status, daily, _ = self._request("GET", "/api/daily-status", cookie=cookie)
        self.assertEqual(status, 200)
        cat_food = daily["categories"][0]["id"]
        cat_market = daily["categories"][1]["id"]

        today = date.today()
        # Pick a second day in the same month (either yesterday or tomorrow if day==1, else day-1)
        if today.day > 1:
            other_day = today.replace(day=today.day - 1)
        else:
            other_day = today.replace(day=2)

        # Two expenses on today (100.00 SAR + 50.00 SAR = 15000 halalas)
        self._request(
            "POST",
            "/api/expenses",
            {
                "amount_halalas": 10000,
                "category_id": cat_food,
                "payment_method": "بطاقة",
                "spent_at": f"{today.isoformat()}T10:00:00",
            },
            cookie=cookie,
        )
        self._request(
            "POST",
            "/api/expenses",
            {
                "amount_halalas": 5000,
                "category_id": cat_market,
                "payment_method": "كاش",
                "spent_at": f"{today.isoformat()}T14:00:00",
            },
            cookie=cookie,
        )
        # One expense on other_day in same month (30.00 SAR = 3000 halalas)
        self._request(
            "POST",
            "/api/expenses",
            {
                "amount_halalas": 3000,
                "category_id": cat_food,
                "payment_method": "بطاقة",
                "spent_at": f"{other_day.isoformat()}T12:00:00",
            },
            cookie=cookie,
        )

        # Total for month = 18000 halalas across 2 active days => daily_average = 9000
        status, summary, _ = self._request("GET", "/api/summaries", cookie=cookie)
        self.assertEqual(status, 200)
        self.assertEqual(summary["today_total_halalas"], 15000)
        self.assertEqual(summary["month_total_halalas"], 18000)
        self.assertEqual(summary["year_total_halalas"], 18000)
        self.assertEqual(summary["active_days"], 2)
        self.assertEqual(summary["daily_average_halalas"], 9000)

        methods = {m["payment_method"]: m["total_halalas"] for m in summary["by_payment_method"]}
        self.assertEqual(methods["بطاقة"], 13000)
        self.assertEqual(methods["كاش"], 5000)

    def test_past_days_uses_historical_daily_limit_and_orders_newest_first(self):
        cookie = self._register_and_cookie("noura")
        status, daily, _ = self._request("GET", "/api/daily-status", cookie=cookie)
        self.assertEqual(status, 200)
        cat_id = daily["categories"][0]["id"]

        today = date.today()
        d1 = (today - timedelta(days=1)).isoformat()
        d2 = (today - timedelta(days=2)).isoformat()

        # Default limit is 20000 halalas (200 SAR).
        # d2: 25000 halalas -> exceeded
        self._request(
            "POST",
            "/api/expenses",
            {
                "amount_halalas": 25000,
                "category_id": cat_id,
                "payment_method": "تحويل",
                "spent_at": f"{d2}T09:00:00",
            },
            cookie=cookie,
        )
        # d1: 10000 halalas -> safe
        self._request(
            "POST",
            "/api/expenses",
            {
                "amount_halalas": 10000,
                "category_id": cat_id,
                "payment_method": "كاش",
                "spent_at": f"{d1}T09:00:00",
            },
            cookie=cookie,
        )

        # Change today's limit to 5000 halalas (50 SAR) - must NOT affect d1 or d2
        status, _, _ = self._request(
            "PUT", "/api/daily-limit", {"daily_limit_halalas": 5000}, cookie=cookie
        )
        self.assertEqual(status, 200)

        status, past, _ = self._request("GET", "/api/past-days", cookie=cookie)
        self.assertEqual(status, 200)
        days = past["days"]
        self.assertEqual([d["date"] for d in days], [d1, d2])
        self.assertEqual(days[0]["daily_limit_halalas"], 20000)
        self.assertEqual(days[0]["status"], "safe")
        self.assertEqual(len(days[0]["items"]), 1)
        self.assertEqual(days[1]["daily_limit_halalas"], 20000)
        self.assertEqual(days[1]["status"], "exceeded")

    def test_edit_delete_expense_and_user_isolation(self):
        c1 = self._register_and_cookie("owner")
        c2 = self._register_and_cookie("other")

        _, daily1, _ = self._request("GET", "/api/daily-status", cookie=c1)
        cat1 = daily1["categories"][0]["id"]
        cat2 = daily1["categories"][1]["id"]

        status, created, _ = self._request(
            "POST",
            "/api/expenses",
            {
                "amount_halalas": 4000,
                "category_id": cat1,
                "payment_method": "كاش",
            },
            cookie=c1,
        )
        self.assertEqual(status, 201)
        exp_id = created["expense"]["id"]

        # Other user cannot edit or delete owner's expense
        status, _, _ = self._request(
            "PUT",
            f"/api/expenses/{exp_id}",
            {"amount_halalas": 9999, "category_id": cat2, "payment_method": "بطاقة"},
            cookie=c2,
        )
        self.assertEqual(status, 404)

        status, _, _ = self._request("DELETE", f"/api/expenses/{exp_id}", cookie=c2)
        self.assertEqual(status, 404)

        # Owner edits expense
        status, updated, _ = self._request(
            "PUT",
            f"/api/expenses/{exp_id}",
            {"amount_halalas": 7500, "category_id": cat2, "payment_method": "بطاقة"},
            cookie=c1,
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["expense"]["amount_halalas"], 7500)
        self.assertEqual(updated["expense"]["payment_method"], "بطاقة")

        # Owner deletes expense
        status, _, _ = self._request("DELETE", f"/api/expenses/{exp_id}", cookie=c1)
        self.assertEqual(status, 200)

        _, daily_after, _ = self._request("GET", "/api/daily-status", cookie=c1)
        self.assertEqual(daily_after["spent_today_halalas"], 0)
        self.assertEqual(len(daily_after["today_expenses"]), 0)


if __name__ == "__main__":
    unittest.main()
