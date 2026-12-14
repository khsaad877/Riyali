import base64
import http.client
import json
import os
import tempfile
import threading
import unittest

from riyali.server import create_server

# Minimal valid 1x1 PNG bytes
VALID_PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class ReceiptsAndCategoriesApiTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "riyali_test.db")
        self.receipts_dir = os.path.join(self.temp_dir.name, "receipts")
        self.server = create_server(
            address=("127.0.0.1", 0),
            db_path=self.db_path,
            receipts_dir=self.receipts_dir,
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temp_dir.cleanup()

    def _request(self, method, path, body=None, cookie=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        req_headers = dict(headers or {})
        payload = None
        if isinstance(body, dict):
            payload = json.dumps(body).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
        elif isinstance(body, (bytes, bytearray)):
            payload = bytes(body)
        if cookie:
            req_headers["Cookie"] = cookie
        conn.request(method, path, body=payload, headers=req_headers)
        resp = conn.getresponse()
        raw = resp.read()
        set_cookie = resp.getheader("Set-Cookie")
        content_type = resp.getheader("Content-Type") or ""
        conn.close()
        if "application/json" in content_type:
            parsed = json.loads(raw.decode("utf-8")) if raw else {}
        else:
            parsed = raw
        return resp.status, parsed, set_cookie, content_type

    def _register_and_cookie(self, username):
        status, _, set_cookie, _ = self._request(
            "POST",
            "/api/auth/register",
            {"username": username, "password": "secret123"},
        )
        self.assertEqual(status, 201)
        return set_cookie.split(";", 1)[0]

    def test_receipt_upload_view_replace_delete_and_user_isolation(self):
        cookie_a = self._register_and_cookie("user_a")
        cookie_b = self._register_and_cookie("user_b")

        status, status_data, _, _ = self._request("GET", "/api/daily-status", cookie=cookie_a)
        self.assertEqual(status, 200)
        cat_id = status_data["categories"][0]["id"]

        # Create expense for user_a
        status, exp_data, _, _ = self._request(
            "POST",
            "/api/expenses",
            {
                "amount_halalas": 4500,
                "category_id": cat_id,
                "payment_method": "كاش",
            },
            cookie=cookie_a,
        )
        self.assertEqual(status, 201)
        expense_id = exp_data["expense"]["id"]

        # Reject invalid image bytes
        status, err, _, _ = self._request(
            "POST",
            f"/api/expenses/{expense_id}/receipt",
            {"image_base64": base64.b64encode(b"not-an-image").decode("ascii")},
            cookie=cookie_a,
        )
        self.assertEqual(status, 400)

        # Upload valid PNG via base64 JSON
        b64_png = base64.b64encode(VALID_PNG_BYTES).decode("ascii")
        status, up_data, _, _ = self._request(
            "POST",
            f"/api/expenses/{expense_id}/receipt",
            {"image_base64": f"data:image/png;base64,{b64_png}"},
            cookie=cookie_a,
        )
        self.assertEqual(status, 200)
        self.assertEqual(up_data["receipt_url"], f"/api/receipts/{expense_id}")

        # Owner can view receipt
        status, raw_img, _, ctype = self._request(
            "GET", f"/api/receipts/{expense_id}", cookie=cookie_a
        )
        self.assertEqual(status, 200)
        self.assertEqual(ctype, "image/png")
        self.assertEqual(raw_img, VALID_PNG_BYTES)

        # Other user is strictly blocked from viewing or deleting
        status, _, _, _ = self._request(
            "GET", f"/api/receipts/{expense_id}", cookie=cookie_b
        )
        self.assertIn(status, (403, 404))

        status, _, _, _ = self._request(
            "DELETE", f"/api/expenses/{expense_id}/receipt", cookie=cookie_b
        )
        self.assertIn(status, (403, 404))

        # Unauthenticated request is blocked
        status, _, _, _ = self._request("GET", f"/api/receipts/{expense_id}")
        self.assertEqual(status, 401)

        # Owner can delete receipt
        status, del_data, _, _ = self._request(
            "DELETE", f"/api/expenses/{expense_id}/receipt", cookie=cookie_a
        )
        self.assertEqual(status, 200)
        self.assertTrue(del_data["ok"])

        status, _, _, _ = self._request(
            "GET", f"/api/receipts/{expense_id}", cookie=cookie_a
        )
        self.assertEqual(status, 404)

    def test_custom_categories_add_and_delete_guards(self):
        cookie = self._register_and_cookie("cat_user")

        # List categories
        status, list_data, _, _ = self._request("GET", "/api/categories", cookie=cookie)
        self.assertEqual(status, 200)
        default_cat = next(c for c in list_data["categories"] if c["is_default"])

        # Cannot delete default category
        status, _, _, _ = self._request(
            "DELETE", f"/api/categories/{default_cat['id']}", cookie=cookie
        )
        self.assertEqual(status, 400)

        # Create custom category
        status, create_data, _, _ = self._request(
            "POST", "/api/categories", {"name": "هدايا"}, cookie=cookie
        )
        self.assertEqual(status, 201)
        custom_id = create_data["category"]["id"]
        self.assertFalse(create_data["category"]["is_default"])

        # Duplicate category name rejected
        status, _, _, _ = self._request(
            "POST", "/api/categories", {"name": "هدايا"}, cookie=cookie
        )
        self.assertEqual(status, 400)

        # Attach an expense to the custom category
        status, exp_data, _, _ = self._request(
            "POST",
            "/api/expenses",
            {
                "amount_halalas": 2500,
                "category_id": custom_id,
                "payment_method": "بطاقة",
            },
            cookie=cookie,
        )
        self.assertEqual(status, 201)
        exp_id = exp_data["expense"]["id"]

        # Cannot delete custom category while in use
        status, _, _, _ = self._request(
            "DELETE", f"/api/categories/{custom_id}", cookie=cookie
        )
        self.assertEqual(status, 400)

        # Delete the expense, then custom category can be deleted
        status, _, _, _ = self._request(
            "DELETE", f"/api/expenses/{exp_id}", cookie=cookie
        )
        self.assertEqual(status, 200)

        status, del_cat, _, _ = self._request(
            "DELETE", f"/api/categories/{custom_id}", cookie=cookie
        )
        self.assertEqual(status, 200)
        self.assertTrue(del_cat["ok"])


if __name__ == "__main__":
    unittest.main()
