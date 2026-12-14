"""Standard-library HTTP server for Riyali."""

import base64
import json
import mimetypes
import os
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional
from urllib.parse import parse_qs, urlparse

from riyali.auth import (
    AuthError,
    change_password,
    get_session_user,
    login_user,
    logout_session,
    register_user,
    update_user_preferences,
)
from riyali.db import get_connection, init_db
from riyali.expenses import (
    ExpenseError,
    create_category,
    create_expense,
    delete_category,
    delete_expense,
    get_daily_status,
    get_past_days,
    get_summaries,
    list_categories,
    set_daily_limit,
    update_expense,
)
from riyali.receipts import (
    MAX_RECEIPT_BYTES,
    delete_receipt,
    get_receipt_file,
    remove_receipt_file,
    save_receipt,
)

SESSION_COOKIE_NAME = "riyali_session"
DEFAULT_STATIC_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static"
)


class RiyaliHTTPServer(ThreadingHTTPServer):
    """HTTP server carrying database path and static directory configuration."""

    def __init__(
        self,
        server_address,
        RequestHandlerClass,
        db_path: str,
        static_dir: str,
        receipts_dir: str,
    ):
        self.db_path = db_path
        self.static_dir = static_dir
        self.receipts_dir = receipts_dir
        super().__init__(server_address, RequestHandlerClass)


class RiyaliRequestHandler(BaseHTTPRequestHandler):
    """HTTP request handler for Riyali API and static assets."""

    def log_message(self, format, *args):
        # Suppress noisy request logs during tests; override if needed.
        pass

    def _send_json(self, status_code: int, payload: dict, headers: Optional[dict] = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if headers:
            for k, v in headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            raise AuthError("صيغة JSON غير صالحة", 400)
        if not isinstance(data, dict):
            raise AuthError("صيغة الطلب غير صالحة", 400)
        return data

    def _get_session_token(self) -> Optional[str]:
        raw_cookie = self.headers.get("Cookie")
        if not raw_cookie:
            return None
        cookie = SimpleCookie()
        cookie.load(raw_cookie)
        morsel = cookie.get(SESSION_COOKIE_NAME)
        return morsel.value if morsel else None

    def _require_user(self, conn) -> Optional[dict]:
        token = self._get_session_token()
        user = get_session_user(conn, token)
        if user is None:
            self._send_json(401, {"error": "يجب تسجيل الدخول أولاً"})
            return None
        return user

    def _session_cookie_header(self, token: str, clear: bool = False) -> str:
        if clear:
            return f"{SESSION_COOKIE_NAME}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"
        return f"{SESSION_COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax"

    def _serve_static(self, rel_path: str) -> None:
        static_root = os.path.abspath(self.server.static_dir)
        target = os.path.abspath(os.path.join(static_root, rel_path))
        if not target.startswith(static_root) or not os.path.isfile(target):
            self.send_error(404, "Not Found")
            return

        if target.endswith(".webmanifest"):
            content_type = "application/manifest+json; charset=utf-8"
        else:
            content_type, _ = mimetypes.guess_type(target)
            if content_type is None:
                content_type = "application/octet-stream"
            if content_type.startswith("text/") or content_type == "application/javascript":
                content_type = f"{content_type}; charset=utf-8"

        with open(target, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/":
            self._serve_static("index.html")
            return
        if path.startswith("/static/"):
            self._serve_static(path[len("/static/"):])
            return
        if path == "/api/auth/me":
            conn = get_connection(self.server.db_path)
            try:
                user = self._require_user(conn)
                if user is not None:
                    self._send_json(200, {"user": user})
            finally:
                conn.close()
            return

        if path in ("/api/daily-status", "/api/summaries", "/api/past-days"):
            conn = get_connection(self.server.db_path)
            try:
                user = self._require_user(conn)
                if user is not None:
                    qs = parse_qs(parsed.query)
                    target_date = qs.get("date", [None])[0]
                    if path == "/api/daily-status":
                        payload = get_daily_status(conn, user["id"], target_date)
                    elif path == "/api/summaries":
                        payload = get_summaries(conn, user["id"], target_date)
                    else:
                        payload = get_past_days(conn, user["id"], target_date)
                    self._send_json(200, payload)
            except ExpenseError as exc:
                self._send_json(exc.status_code, {"error": exc.message})
            finally:
                conn.close()
            return

        if path == "/api/categories":
            conn = get_connection(self.server.db_path)
            try:
                user = self._require_user(conn)
                if user is not None:
                    self._send_json(200, {"categories": list_categories(conn, user["id"])})
            finally:
                conn.close()
            return

        if path.startswith("/api/receipts/"):
            raw_id = path[len("/api/receipts/"):]
            if not raw_id.isdigit():
                self._send_json(404, {"error": "المسار غير موجود"})
                return
            conn = get_connection(self.server.db_path)
            try:
                user = self._require_user(conn)
                if user is None:
                    return
                abs_path, mime_type = get_receipt_file(
                    conn, self.server.receipts_dir, user["id"], int(raw_id)
                )
                with open(abs_path, "rb") as handle:
                    data = handle.read()
                self.send_response(200)
                self.send_header("Content-Type", mime_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "private, max-age=3600")
                self.end_headers()
                self.wfile.write(data)
            except ExpenseError as exc:
                self._send_json(exc.status_code, {"error": exc.message})
            finally:
                conn.close()
            return

        self._send_json(404, {"error": "المسار غير موجود"})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        conn = get_connection(self.server.db_path)
        try:
            if path == "/api/auth/register":
                body = self._read_json_body()
                user, token = register_user(
                    conn, body.get("username", ""), body.get("password", "")
                )
                self._send_json(
                    201,
                    {"user": user},
                    headers={"Set-Cookie": self._session_cookie_header(token)},
                )
                return

            if path == "/api/auth/login":
                body = self._read_json_body()
                user, token = login_user(
                    conn, body.get("username", ""), body.get("password", "")
                )
                self._send_json(
                    200,
                    {"user": user},
                    headers={"Set-Cookie": self._session_cookie_header(token)},
                )
                return

            if path == "/api/auth/logout":
                token = self._get_session_token()
                logout_session(conn, token)
                self._send_json(
                    200,
                    {"ok": True},
                    headers={"Set-Cookie": self._session_cookie_header("", clear=True)},
                )
                return

            if path == "/api/auth/change-password":
                user = self._require_user(conn)
                if user is None:
                    return
                body = self._read_json_body()
                change_password(
                    conn,
                    user["id"],
                    body.get("current_password", ""),
                    body.get("new_password", ""),
                )
                self._send_json(200, {"ok": True})
                return

            if path == "/api/expenses":
                user = self._require_user(conn)
                if user is None:
                    return
                body = self._read_json_body()
                expense = create_expense(
                    conn,
                    user["id"],
                    body.get("amount_halalas"),
                    body.get("category_id"),
                    body.get("payment_method", ""),
                    body.get("spent_at"),
                )
                self._send_json(201, {"expense": expense})
                return

            if path.startswith("/api/expenses/") and path.endswith("/receipt"):
                raw_id = path[len("/api/expenses/"):-len("/receipt")]
                if not raw_id.isdigit():
                    self._send_json(404, {"error": "المسار غير موجود"})
                    return
                user = self._require_user(conn)
                if user is None:
                    return
                image_bytes = self._read_receipt_bytes()
                result = save_receipt(
                    conn, self.server.receipts_dir, user["id"], int(raw_id), image_bytes
                )
                self._send_json(200, result)
                return

            if path.startswith("/api/expenses/"):
                raw_id = path[len("/api/expenses/"):]
                if not raw_id.isdigit():
                    self._send_json(404, {"error": "المسار غير موجود"})
                    return
                user = self._require_user(conn)
                if user is None:
                    return
                body = self._read_json_body()
                expense = update_expense(
                    conn,
                    user["id"],
                    int(raw_id),
                    body.get("amount_halalas"),
                    body.get("category_id"),
                    body.get("payment_method", ""),
                    body.get("spent_at"),
                )
                self._send_json(200, {"expense": expense})
                return

            if path == "/api/categories":
                user = self._require_user(conn)
                if user is None:
                    return
                body = self._read_json_body()
                cat = create_category(conn, user["id"], body.get("name", ""))
                self._send_json(201, {"category": cat})
                return

            if path.startswith("/api/expenses/") and path.endswith("/receipt"):
                raw_id = path[len("/api/expenses/"):-len("/receipt")]
                if not raw_id.isdigit():
                    self._send_json(404, {"error": "المسار غير موجود"})
                    return
                user = self._require_user(conn)
                if user is None:
                    return
                image_bytes = self._read_receipt_bytes()
                result = save_receipt(
                    conn, self.server.receipts_dir, user["id"], int(raw_id), image_bytes
                )
                self._send_json(200, result)
                return

            if path == "/api/preferences":
                user = self._require_user(conn)
                if user is None:
                    return
                body = self._read_json_body()
                updated_user = update_user_preferences(
                    conn, user["id"], body.get("theme"), body.get("dark_mode")
                )
                self._send_json(200, {"user": updated_user})
                return

            self._send_json(404, {"error": "المسار غير موجود"})
        except (AuthError, ExpenseError) as exc:
            self._send_json(exc.status_code, {"error": exc.message})
        finally:
            conn.close()

    def _read_receipt_bytes(self) -> bytes:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            raise ExpenseError("ملف الفاتورة فارغ", 400)
        # Allow base64 JSON overhead (~1.37x) when Content-Type is JSON
        content_type = (self.headers.get("Content-Type") or "").lower()
        max_body = MAX_RECEIPT_BYTES * 2 if "application/json" in content_type else MAX_RECEIPT_BYTES
        if length > max_body:
            raise ExpenseError("حجم الفاتورة يتجاوز الحد المسموح (5 ميجابايت)", 400)
        raw = self.rfile.read(length)
        if "application/json" in content_type:
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ExpenseError("بيانات JSON غير صالحة", 400)
            b64 = data.get("image_base64", "")
            if not isinstance(b64, str) or not b64.strip():
                raise ExpenseError("ملف الفاتورة فارغ", 400)
            if "," in b64 and b64.strip().startswith("data:"):
                b64 = b64.split(",", 1)[1]
            try:
                return base64.b64decode(b64, validate=True)
            except Exception:
                raise ExpenseError("صيغة base64 غير صالحة", 400)
        return raw

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path

        conn = get_connection(self.server.db_path)
        try:
            if path.startswith("/api/expenses/") and path.endswith("/receipt"):
                raw_id = path[len("/api/expenses/"):-len("/receipt")]
                if not raw_id.isdigit():
                    self._send_json(404, {"error": "المسار غير موجود"})
                    return
                user = self._require_user(conn)
                if user is None:
                    return
                delete_receipt(conn, self.server.receipts_dir, user["id"], int(raw_id))
                self._send_json(200, {"ok": True})
                return

            if path.startswith("/api/expenses/") and path.endswith("/receipt"):
                raw_id = path[len("/api/expenses/"):-len("/receipt")]
                if not raw_id.isdigit():
                    self._send_json(404, {"error": "المسار غير موجود"})
                    return
                user = self._require_user(conn)
                if user is None:
                    return
                image_bytes = self._read_receipt_bytes()
                result = save_receipt(
                    conn, self.server.receipts_dir, user["id"], int(raw_id), image_bytes
                )
                self._send_json(200, result)
                return

            if path.startswith("/api/expenses/"):
                raw_id = path[len("/api/expenses/"):]
                if not raw_id.isdigit():
                    self._send_json(404, {"error": "المسار غير موجود"})
                    return
                user = self._require_user(conn)
                if user is None:
                    return
                old_receipt = delete_expense(conn, user["id"], int(raw_id))
                remove_receipt_file(self.server.receipts_dir, old_receipt)
                self._send_json(200, {"ok": True})
                return

            if path.startswith("/api/categories/"):
                raw_id = path[len("/api/categories/"):]
                if not raw_id.isdigit():
                    self._send_json(404, {"error": "المسار غير موجود"})
                    return
                user = self._require_user(conn)
                if user is None:
                    return
                delete_category(conn, user["id"], int(raw_id))
                self._send_json(200, {"ok": True})
                return

            self._send_json(404, {"error": "المسار غير موجود"})
        except (AuthError, ExpenseError) as exc:
            self._send_json(exc.status_code, {"error": exc.message})
        finally:
            conn.close()

    def do_PUT(self):
        parsed = urlparse(self.path)
        path = parsed.path

        conn = get_connection(self.server.db_path)
        try:
            if path == "/api/daily-limit":
                user = self._require_user(conn)
                if user is None:
                    return
                body = self._read_json_body()
                daily_limit = set_daily_limit(
                    conn,
                    user["id"],
                    body.get("daily_limit_halalas"),
                )
                self._send_json(200, {"daily_limit": daily_limit})
                return

            if path.startswith("/api/expenses/") and path.endswith("/receipt"):
                raw_id = path[len("/api/expenses/"):-len("/receipt")]
                if not raw_id.isdigit():
                    self._send_json(404, {"error": "المسار غير موجود"})
                    return
                user = self._require_user(conn)
                if user is None:
                    return
                image_bytes = self._read_receipt_bytes()
                result = save_receipt(
                    conn, self.server.receipts_dir, user["id"], int(raw_id), image_bytes
                )
                self._send_json(200, result)
                return

            if path.startswith("/api/expenses/"):
                raw_id = path[len("/api/expenses/"):]
                if not raw_id.isdigit():
                    self._send_json(404, {"error": "المسار غير موجود"})
                    return
                user = self._require_user(conn)
                if user is None:
                    return
                body = self._read_json_body()
                expense = update_expense(
                    conn,
                    user["id"],
                    int(raw_id),
                    body.get("amount_halalas"),
                    body.get("category_id"),
                    body.get("payment_method", ""),
                    body.get("spent_at"),
                )
                self._send_json(200, {"expense": expense})
                return

            if path == "/api/categories":
                user = self._require_user(conn)
                if user is None:
                    return
                body = self._read_json_body()
                cat = create_category(conn, user["id"], body.get("name", ""))
                self._send_json(201, {"category": cat})
                return

            if path.startswith("/api/expenses/") and path.endswith("/receipt"):
                raw_id = path[len("/api/expenses/"):-len("/receipt")]
                if not raw_id.isdigit():
                    self._send_json(404, {"error": "المسار غير موجود"})
                    return
                user = self._require_user(conn)
                if user is None:
                    return
                image_bytes = self._read_receipt_bytes()
                result = save_receipt(
                    conn, self.server.receipts_dir, user["id"], int(raw_id), image_bytes
                )
                self._send_json(200, result)
                return

            if path == "/api/preferences":
                user = self._require_user(conn)
                if user is None:
                    return
                body = self._read_json_body()
                updated_user = update_user_preferences(
                    conn, user["id"], body.get("theme"), body.get("dark_mode")
                )
                self._send_json(200, {"user": updated_user})
                return

            self._send_json(404, {"error": "المسار غير موجود"})
        except (AuthError, ExpenseError) as exc:
            self._send_json(exc.status_code, {"error": exc.message})
        finally:
            conn.close()

    def _read_receipt_bytes(self) -> bytes:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            raise ExpenseError("ملف الفاتورة فارغ", 400)
        # Allow base64 JSON overhead (~1.37x) when Content-Type is JSON
        content_type = (self.headers.get("Content-Type") or "").lower()
        max_body = MAX_RECEIPT_BYTES * 2 if "application/json" in content_type else MAX_RECEIPT_BYTES
        if length > max_body:
            raise ExpenseError("حجم الفاتورة يتجاوز الحد المسموح (5 ميجابايت)", 400)
        raw = self.rfile.read(length)
        if "application/json" in content_type:
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ExpenseError("بيانات JSON غير صالحة", 400)
            b64 = data.get("image_base64", "")
            if not isinstance(b64, str) or not b64.strip():
                raise ExpenseError("ملف الفاتورة فارغ", 400)
            if "," in b64 and b64.strip().startswith("data:"):
                b64 = b64.split(",", 1)[1]
            try:
                return base64.b64decode(b64, validate=True)
            except Exception:
                raise ExpenseError("صيغة base64 غير صالحة", 400)
        return raw

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path

        conn = get_connection(self.server.db_path)
        try:
            if path.startswith("/api/expenses/") and path.endswith("/receipt"):
                raw_id = path[len("/api/expenses/"):-len("/receipt")]
                if not raw_id.isdigit():
                    self._send_json(404, {"error": "المسار غير موجود"})
                    return
                user = self._require_user(conn)
                if user is None:
                    return
                delete_receipt(conn, self.server.receipts_dir, user["id"], int(raw_id))
                self._send_json(200, {"ok": True})
                return

            if path.startswith("/api/expenses/") and path.endswith("/receipt"):
                raw_id = path[len("/api/expenses/"):-len("/receipt")]
                if not raw_id.isdigit():
                    self._send_json(404, {"error": "المسار غير موجود"})
                    return
                user = self._require_user(conn)
                if user is None:
                    return
                image_bytes = self._read_receipt_bytes()
                result = save_receipt(
                    conn, self.server.receipts_dir, user["id"], int(raw_id), image_bytes
                )
                self._send_json(200, result)
                return

            if path.startswith("/api/expenses/"):
                raw_id = path[len("/api/expenses/"):]
                if not raw_id.isdigit():
                    self._send_json(404, {"error": "المسار غير موجود"})
                    return
                user = self._require_user(conn)
                if user is None:
                    return
                old_receipt = delete_expense(conn, user["id"], int(raw_id))
                remove_receipt_file(self.server.receipts_dir, old_receipt)
                self._send_json(200, {"ok": True})
                return

            if path.startswith("/api/categories/"):
                raw_id = path[len("/api/categories/"):]
                if not raw_id.isdigit():
                    self._send_json(404, {"error": "المسار غير موجود"})
                    return
                user = self._require_user(conn)
                if user is None:
                    return
                delete_category(conn, user["id"], int(raw_id))
                self._send_json(200, {"ok": True})
                return

            self._send_json(404, {"error": "المسار غير موجود"})
        except (AuthError, ExpenseError) as exc:
            self._send_json(exc.status_code, {"error": exc.message})
        finally:
            conn.close()


def create_server(
    address=("127.0.0.1", 8000),
    db_path: str = "data/riyali.db",
    static_dir: str = DEFAULT_STATIC_DIR,
    receipts_dir: Optional[str] = None,
) -> RiyaliHTTPServer:
    """Initialize the database and return a configured RiyaliHTTPServer."""
    init_db(db_path)
    resolved_receipts_dir = receipts_dir or os.path.join(
        os.path.dirname(os.path.abspath(db_path)), "receipts"
    )
    os.makedirs(resolved_receipts_dir, exist_ok=True)
    return RiyaliHTTPServer(
        address,
        RiyaliRequestHandler,
        db_path=db_path,
        static_dir=static_dir,
        receipts_dir=resolved_receipts_dir,
    )
