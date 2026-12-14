"""Authentication, password hashing, and session management."""

import hashlib
import hmac
import secrets
import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from riyali.db import DEFAULT_CATEGORIES, DEFAULT_DAILY_LIMIT_HALALAS

PBKDF2_ITERATIONS = 100_000
SESSION_TTL_DAYS = 30
DEFAULT_THEME = "rajhi"
VALID_THEMES = ("rajhi", "500", "100", "50", "10", "5")


class AuthError(Exception):
    """Base authentication error with HTTP status code."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(password: str, salt: Optional[str] = None) -> tuple:
    """Hash a password with PBKDF2-HMAC-SHA256 and a random salt."""
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    )
    return digest.hex(), salt


def verify_password(password: str, password_hash: str, password_salt: str) -> bool:
    """Verify a plaintext password against stored hash and salt."""
    computed, _ = hash_password(password, salt=password_salt)
    return hmac.compare_digest(computed, password_hash)


def _create_session(conn: sqlite3.Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = _utc_now()
    expires = now + timedelta(days=SESSION_TTL_DAYS)
    conn.execute(
        "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (token, user_id, now.isoformat(), expires.isoformat()),
    )
    return token


def register_user(conn: sqlite3.Connection, username: str, password: str) -> tuple:
    """Register a new user, seed initial daily limit & categories, and start a session."""
    clean_username = (username or "").strip()
    if not clean_username:
        raise AuthError("اسم المستخدم مطلوب", 400)
    if not password or len(password) < 4:
        raise AuthError("كلمة المرور يجب أن تكون 4 أحرف على الأقل", 400)

    pw_hash, pw_salt = hash_password(password)
    now_iso = _utc_now().isoformat()
    today_iso = date.today().isoformat()

    try:
        cur = conn.execute(
            "INSERT INTO users (username, password_hash, password_salt, created_at) VALUES (?, ?, ?, ?)",
            (clean_username, pw_hash, pw_salt, now_iso),
        )
    except sqlite3.IntegrityError:
        raise AuthError("اسم المستخدم مسجل مسبقاً", 409)

    user_id = cur.lastrowid
    conn.execute(
        "INSERT INTO daily_limits (user_id, effective_date, daily_limit_halalas, created_at) VALUES (?, ?, ?, ?)",
        (user_id, today_iso, DEFAULT_DAILY_LIMIT_HALALAS, now_iso),
    )
    for idx, cat_name in enumerate(DEFAULT_CATEGORIES):
        conn.execute(
            "INSERT INTO categories (user_id, name, is_default, sort_order) VALUES (?, ?, 1, ?)",
            (user_id, cat_name, idx),
        )

    token = _create_session(conn, user_id)
    conn.commit()
    return {
        "id": user_id,
        "username": clean_username,
        "theme": DEFAULT_THEME,
        "dark_mode": False,
    }, token


def login_user(conn: sqlite3.Connection, username: str, password: str) -> tuple:
    """Authenticate user credentials and return (user_dict, session_token)."""
    clean_username = (username or "").strip()
    row = conn.execute(
        "SELECT id, username, password_hash, password_salt, theme, dark_mode FROM users WHERE username = ?",
        (clean_username,),
    ).fetchone()

    if row is None or not verify_password(password or "", row["password_hash"], row["password_salt"]):
        raise AuthError("اسم المستخدم أو كلمة المرور غير صحيحة", 401)

    token = _create_session(conn, row["id"])
    conn.commit()
    return {
        "id": row["id"],
        "username": row["username"],
        "theme": row["theme"],
        "dark_mode": bool(row["dark_mode"]),
    }, token


def get_session_user(conn: sqlite3.Connection, token: Optional[str]) -> Optional[dict]:
    """Return the authenticated user for a valid, unexpired session token."""
    if not token:
        return None
    row = conn.execute(
        """
        SELECT u.id, u.username, u.theme, u.dark_mode, s.expires_at
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token = ?
        """,
        (token,),
    ).fetchone()
    if row is None:
        return None

    expires_at = datetime.fromisoformat(row["expires_at"])
    if expires_at < _utc_now():
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()
        return None

    return {
        "id": row["id"],
        "username": row["username"],
        "theme": row["theme"],
        "dark_mode": bool(row["dark_mode"]),
    }


def logout_session(conn: sqlite3.Connection, token: Optional[str]) -> None:
    """Delete a session token if present."""
    if token:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()


def change_password(
    conn: sqlite3.Connection,
    user_id: int,
    current_password: str,
    new_password: str,
) -> None:
    """Verify current password and update to a new password."""
    if not new_password or len(new_password) < 4:
        raise AuthError("كلمة المرور الجديدة يجب أن تكون 4 أحرف على الأقل", 400)

    row = conn.execute(
        "SELECT password_hash, password_salt FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if row is None:
        raise AuthError("المستخدم غير موجود", 404)

    if not verify_password(current_password or "", row["password_hash"], row["password_salt"]):
        raise AuthError("كلمة المرور الحالية غير صحيحة", 400)

    new_hash, new_salt = hash_password(new_password)
    conn.execute(
        "UPDATE users SET password_hash = ?, password_salt = ? WHERE id = ?",
        (new_hash, new_salt, user_id),
    )
    conn.commit()


def update_user_preferences(
    conn: sqlite3.Connection,
    user_id: int,
    theme: object,
    dark_mode: object,
) -> dict:
    """Validate and persist theme and dark_mode preferences for a user."""
    if not isinstance(theme, str) or theme not in VALID_THEMES:
        raise AuthError("الثيم المحدد غير صالح", 400)
    if not isinstance(dark_mode, bool):
        raise AuthError("قيمة الوضع الداكن يجب أن تكون منطقية", 400)

    conn.execute(
        "UPDATE users SET theme = ?, dark_mode = ? WHERE id = ?",
        (theme, 1 if dark_mode else 0, user_id),
    )
    conn.commit()
    row = conn.execute(
        "SELECT id, username, theme, dark_mode FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if row is None:
        raise AuthError("المستخدم غير موجود", 404)
    return {
        "id": row["id"],
        "username": row["username"],
        "theme": row["theme"],
        "dark_mode": bool(row["dark_mode"]),
    }
