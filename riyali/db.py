"""SQLite database connection and schema initialization."""

import os
import sqlite3
from datetime import date, datetime, timezone

VALID_THEMES = ("rajhi", "500", "100", "50", "10", "5")
DEFAULT_DAILY_LIMIT_HALALAS = 20000  # 200.00 SAR

DEFAULT_CATEGORIES = (
    "تحويل",
    "سوبرماركت",
    "أكل",
    "ترفيه",
    "مواصلات",
    "فواتير",
    "تسوق",
    "أخرى",
)

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    theme TEXT NOT NULL DEFAULT 'rajhi',
    dark_mode INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS daily_limits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    effective_date TEXT NOT NULL,
    daily_limit_halalas INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (user_id, effective_date),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 0,
    UNIQUE (user_id, name),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    amount_halalas INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    payment_method TEXT NOT NULL CHECK (payment_method IN ('كاش', 'بطاقة', 'تحويل')),
    spent_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    receipt_path TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (category_id) REFERENCES categories(id)
);

CREATE INDEX IF NOT EXISTS idx_expenses_user_spent_at ON expenses(user_id, spent_at);
"""


def get_connection(db_path: str) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys and Row factory enabled."""
    parent = os.path.dirname(os.path.abspath(db_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str) -> None:
    """Initialize all required SQLite tables if they do not exist."""
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        user_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(users)").fetchall()
        }
        if "theme" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN theme TEXT NOT NULL DEFAULT 'rajhi'")
        if "dark_mode" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN dark_mode INTEGER NOT NULL DEFAULT 0")
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(expenses)").fetchall()
        }
        if "receipt_path" not in cols:
            conn.execute("ALTER TABLE expenses ADD COLUMN receipt_path TEXT")
        ensure_default_user(conn)
        conn.commit()
    finally:
        conn.close()


def ensure_default_user(conn: sqlite3.Connection) -> dict:
    """Return the default single-user profile, creating it if absent."""
    row = conn.execute(
        "SELECT id, username, theme, dark_mode FROM users ORDER BY id ASC LIMIT 1"
    ).fetchone()
    if row is not None:
        return {
            "id": row["id"],
            "username": row["username"],
            "theme": row["theme"] or "rajhi",
            "dark_mode": bool(row["dark_mode"]),
        }

    now_iso = datetime.now(timezone.utc).isoformat()
    today_iso = date.today().isoformat()
    cur = conn.execute(
        "INSERT INTO users (username, password_hash, password_salt, theme, dark_mode, created_at) "
        "VALUES (?, '', '', 'rajhi', 0, ?)",
        ("ريالي", now_iso),
    )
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
    conn.commit()
    return {
        "id": user_id,
        "username": "ريالي",
        "theme": "rajhi",
        "dark_mode": False,
    }


def update_user_preferences(
    conn: sqlite3.Connection,
    user_id: int,
    theme: str,
    dark_mode: bool,
) -> dict:
    """Validate and persist theme and dark_mode preferences."""
    if theme not in VALID_THEMES:
        raise ValueError("الثيم غير مدعوم")
    if not isinstance(dark_mode, bool):
        raise ValueError("قيمة الوضع الداكن غير صالحة")
    conn.execute(
        "UPDATE users SET theme = ?, dark_mode = ? WHERE id = ?",
        (theme, 1 if dark_mode else 0, user_id),
    )
    conn.commit()
    return ensure_default_user(conn)
