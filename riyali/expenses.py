"""Expense recording, effective-dated daily limits, and daily status logic."""

from datetime import date, datetime, timezone
from typing import Optional

from riyali.db import DEFAULT_DAILY_LIMIT_HALALAS

PAYMENT_METHODS = ("كاش", "بطاقة", "تحويل")


class ExpenseError(Exception):
    """Domain/validation error for expense and daily limit operations."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _validate_positive_int(value, field_label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ExpenseError(f"{field_label} يجب أن يكون رقماً صحيحاً موجباً", 400)
    return value


def _normalize_spent_at(spent_at: Optional[str]) -> str:
    if spent_at is None or str(spent_at).strip() == "":
        return datetime.now().replace(microsecond=0).isoformat()
    raw = str(spent_at).strip()
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        raise ExpenseError("صيغة تاريخ ووقت المصروف غير صالحة", 400)
    return parsed.replace(microsecond=0).isoformat()


def create_expense(
    conn,
    user_id: int,
    amount_halalas,
    category_id,
    payment_method: str,
    spent_at: Optional[str] = None,
) -> dict:
    """Validate and insert a new expense for the given user."""
    amount = _validate_positive_int(amount_halalas, "المبلغ")
    cat_id = _validate_positive_int(category_id, "التصنيف")

    if payment_method not in PAYMENT_METHODS:
        raise ExpenseError("طريقة الدفع غير صالحة", 400)

    cat_row = conn.execute(
        "SELECT id, name FROM categories WHERE id = ? AND user_id = ?",
        (cat_id, user_id),
    ).fetchone()
    if cat_row is None:
        raise ExpenseError("التصنيف غير موجود", 400)

    spent_at_iso = _normalize_spent_at(spent_at)
    created_at_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    cursor = conn.execute(
        """
        INSERT INTO expenses (user_id, amount_halalas, category_id, payment_method, spent_at, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (user_id, amount, cat_id, payment_method, spent_at_iso, created_at_iso),
    )
    conn.commit()

    return {
        "id": cursor.lastrowid,
        "user_id": user_id,
        "amount_halalas": amount,
        "category_id": cat_id,
        "category_name": cat_row["name"],
        "payment_method": payment_method,
        "spent_at": spent_at_iso,
        "created_at": created_at_iso,
    }


def get_effective_daily_limit(conn, user_id: int, target_date: str) -> int:
    """Return the daily limit in halalas effective on target_date (YYYY-MM-DD)."""
    row = conn.execute(
        """
        SELECT daily_limit_halalas
        FROM daily_limits
        WHERE user_id = ? AND effective_date <= ?
        ORDER BY effective_date DESC
        LIMIT 1
        """,
        (user_id, target_date),
    ).fetchone()
    if row is None:
        return DEFAULT_DAILY_LIMIT_HALALAS
    return int(row["daily_limit_halalas"])


def set_daily_limit(
    conn,
    user_id: int,
    daily_limit_halalas,
    effective_date: Optional[str] = None,
) -> dict:
    """Set or update the user's daily limit starting from effective_date (defaults to today)."""
    limit_halalas = _validate_positive_int(daily_limit_halalas, "الحد اليومي")
    eff_date = effective_date or date.today().isoformat()
    try:
        date.fromisoformat(eff_date)
    except ValueError:
        raise ExpenseError("صيغة التاريخ غير صالحة", 400)

    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    conn.execute(
        """
        INSERT INTO daily_limits (user_id, effective_date, daily_limit_halalas, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(user_id, effective_date)
        DO UPDATE SET daily_limit_halalas = excluded.daily_limit_halalas
        """,
        (user_id, eff_date, limit_halalas, now_iso),
    )
    conn.commit()
    return {
        "effective_date": eff_date,
        "daily_limit_halalas": limit_halalas,
    }


def _compute_limit_status(spent_halalas: int, daily_limit_halalas: int) -> str:
    if spent_halalas >= daily_limit_halalas:
        return "exceeded"
    if spent_halalas * 100 >= daily_limit_halalas * 80:
        return "near_limit"
    return "safe"


def _format_expense_row(row) -> dict:
    item = dict(row)
    has_receipt = bool(item.pop("receipt_path", None))
    item["has_receipt"] = has_receipt
    item["receipt_url"] = f"/api/receipts/{item['id']}" if has_receipt else None
    return item


def get_daily_status(conn, user_id: int, target_date: Optional[str] = None) -> dict:
    """Return spent_today_halalas, effective daily limit, threshold status, today's expenses, and categories."""
    day = target_date or date.today().isoformat()
    try:
        date.fromisoformat(day)
    except ValueError:
        raise ExpenseError("صيغة التاريخ غير صالحة", 400)

    rows = conn.execute(
        """
        SELECT e.id, e.amount_halalas, e.category_id, c.name AS category_name,
               e.payment_method, e.spent_at, e.created_at, e.receipt_path
        FROM expenses e
        JOIN categories c ON c.id = e.category_id
        WHERE e.user_id = ? AND substr(e.spent_at, 1, 10) = ?
        ORDER BY e.spent_at DESC, e.id DESC
        """,
        (user_id, day),
    ).fetchall()

    today_expenses = [_format_expense_row(r) for r in rows]
    spent_today_halalas = sum(item["amount_halalas"] for item in today_expenses)
    daily_limit_halalas = get_effective_daily_limit(conn, user_id, day)

    if daily_limit_halalas > 0:
        percentage = round((spent_today_halalas / daily_limit_halalas) * 100, 1)
    else:
        percentage = 0.0

    status = _compute_limit_status(spent_today_halalas, daily_limit_halalas)

    cat_rows = conn.execute(
        """
        SELECT id, name, is_default, sort_order
        FROM categories
        WHERE user_id = ?
        ORDER BY sort_order ASC, id ASC
        """,
        (user_id,),
    ).fetchall()

    return {
        "date": day,
        "spent_today_halalas": spent_today_halalas,
        "daily_limit_halalas": daily_limit_halalas,
        "percentage": percentage,
        "status": status,
        "today_expenses": today_expenses,
        "categories": [dict(c) for c in cat_rows],
    }


def update_expense(
    conn,
    user_id: int,
    expense_id: int,
    amount_halalas,
    category_id,
    payment_method: str,
    spent_at: Optional[str] = None,
) -> dict:
    """Update an existing expense owned by user_id."""
    existing = conn.execute(
        "SELECT id, spent_at, created_at FROM expenses WHERE id = ? AND user_id = ?",
        (expense_id, user_id),
    ).fetchone()
    if existing is None:
        raise ExpenseError("المصروف غير موجود", 404)

    amount = _validate_positive_int(amount_halalas, "المبلغ")
    cat_id = _validate_positive_int(category_id, "التصنيف")
    if payment_method not in PAYMENT_METHODS:
        raise ExpenseError("طريقة الدفع غير صالحة", 400)

    cat_row = conn.execute(
        "SELECT id, name FROM categories WHERE id = ? AND user_id = ?",
        (cat_id, user_id),
    ).fetchone()
    if cat_row is None:
        raise ExpenseError("التصنيف غير موجود", 400)

    spent_at_iso = (
        _normalize_spent_at(spent_at)
        if spent_at is not None and str(spent_at).strip() != ""
        else existing["spent_at"]
    )

    conn.execute(
        """
        UPDATE expenses
        SET amount_halalas = ?, category_id = ?, payment_method = ?, spent_at = ?
        WHERE id = ? AND user_id = ?
        """,
        (amount, cat_id, payment_method, spent_at_iso, expense_id, user_id),
    )
    conn.commit()

    return {
        "id": expense_id,
        "user_id": user_id,
        "amount_halalas": amount,
        "category_id": cat_id,
        "category_name": cat_row["name"],
        "payment_method": payment_method,
        "spent_at": spent_at_iso,
        "created_at": existing["created_at"],
    }


def delete_expense(conn, user_id: int, expense_id: int) -> Optional[str]:
    """Delete an expense owned by user_id and return its receipt_path if any."""
    row = conn.execute(
        "SELECT receipt_path FROM expenses WHERE id = ? AND user_id = ?",
        (expense_id, user_id),
    ).fetchone()
    if row is None:
        raise ExpenseError("المصروف غير موجود", 404)
    conn.execute(
        "DELETE FROM expenses WHERE id = ? AND user_id = ?",
        (expense_id, user_id),
    )
    conn.commit()
    return row["receipt_path"]


def get_summaries(conn, user_id: int, target_date: Optional[str] = None) -> dict:
    """Return today/month/year totals, active-day daily average, and category/payment breakdowns."""
    day = target_date or date.today().isoformat()
    try:
        date.fromisoformat(day)
    except ValueError:
        raise ExpenseError("صيغة التاريخ غير صالحة", 400)

    month_prefix = day[:7]
    year_prefix = day[:4]

    totals_row = conn.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN substr(spent_at, 1, 10) = ? THEN amount_halalas ELSE 0 END), 0) AS today_total,
            COALESCE(SUM(CASE WHEN substr(spent_at, 1, 7) = ? THEN amount_halalas ELSE 0 END), 0) AS month_total,
            COALESCE(SUM(CASE WHEN substr(spent_at, 1, 4) = ? THEN amount_halalas ELSE 0 END), 0) AS year_total,
            COUNT(DISTINCT CASE WHEN substr(spent_at, 1, 7) = ? THEN substr(spent_at, 1, 10) END) AS active_days
        FROM expenses
        WHERE user_id = ? AND substr(spent_at, 1, 4) = ?
        """,
        (day, month_prefix, year_prefix, month_prefix, user_id, year_prefix),
    ).fetchone()

    today_total = int(totals_row["today_total"])
    month_total = int(totals_row["month_total"])
    year_total = int(totals_row["year_total"])
    active_days = int(totals_row["active_days"])
    daily_average = round(month_total / active_days) if active_days > 0 else 0

    cat_rows = conn.execute(
        """
        SELECT e.category_id, c.name AS category_name, SUM(e.amount_halalas) AS total_halalas
        FROM expenses e
        JOIN categories c ON c.id = e.category_id
        WHERE e.user_id = ? AND substr(e.spent_at, 1, 7) = ?
        GROUP BY e.category_id, c.name
        ORDER BY total_halalas DESC
        """,
        (user_id, month_prefix),
    ).fetchall()

    method_rows = conn.execute(
        """
        SELECT payment_method, SUM(amount_halalas) AS total_halalas
        FROM expenses
        WHERE user_id = ? AND substr(spent_at, 1, 7) = ?
        GROUP BY payment_method
        ORDER BY total_halalas DESC
        """,
        (user_id, month_prefix),
    ).fetchall()

    return {
        "date": day,
        "today_total_halalas": today_total,
        "month_total_halalas": month_total,
        "year_total_halalas": year_total,
        "active_days": active_days,
        "daily_average_halalas": daily_average,
        "by_category": [dict(r) for r in cat_rows],
        "by_payment_method": [dict(r) for r in method_rows],
    }


def get_past_days(conn, user_id: int, target_date: Optional[str] = None) -> dict:
    """Return past days (date < today) ordered newest-first with historical limit status and items."""
    day = target_date or date.today().isoformat()
    try:
        date.fromisoformat(day)
    except ValueError:
        raise ExpenseError("صيغة التاريخ غير صالحة", 400)

    rows = conn.execute(
        """
        SELECT e.id, e.amount_halalas, e.category_id, c.name AS category_name,
               e.payment_method, e.spent_at, e.created_at, e.receipt_path
        FROM expenses e
        JOIN categories c ON c.id = e.category_id
        WHERE e.user_id = ? AND substr(e.spent_at, 1, 10) < ?
        ORDER BY substr(e.spent_at, 1, 10) DESC, e.spent_at DESC, e.id DESC
        """,
        (user_id, day),
    ).fetchall()

    days_map = {}
    for row in rows:
        item = _format_expense_row(row)
        d = item["spent_at"][:10]
        if d not in days_map:
            days_map[d] = []
        days_map[d].append(item)

    days_list = []
    for d in sorted(days_map.keys(), reverse=True):
        items = days_map[d]
        total_halalas = sum(i["amount_halalas"] for i in items)
        limit_halalas = get_effective_daily_limit(conn, user_id, d)
        days_list.append(
            {
                "date": d,
                "total_halalas": total_halalas,
                "daily_limit_halalas": limit_halalas,
                "status": _compute_limit_status(total_halalas, limit_halalas),
                "items": items,
            }
        )

    return {"days": days_list}


def list_categories(conn, user_id: int) -> list:
    """Return all categories for user_id ordered by default/sort_order."""
    rows = conn.execute(
        """
        SELECT id, name, is_default, sort_order
        FROM categories
        WHERE user_id = ?
        ORDER BY is_default DESC, sort_order ASC, id ASC
        """,
        (user_id,),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "is_default": bool(r["is_default"]),
            "sort_order": r["sort_order"],
        }
        for r in rows
    ]


def create_category(conn, user_id: int, name: str) -> dict:
    """Create a custom (non-default) category for user_id."""
    clean = str(name or "").strip()
    if not clean or len(clean) > 40:
        raise ExpenseError("اسم التصنيف يجب أن يكون بين 1 و 40 حرفاً", 400)

    existing = conn.execute(
        "SELECT id FROM categories WHERE user_id = ? AND name = ?",
        (user_id, clean),
    ).fetchone()
    if existing is not None:
        raise ExpenseError("التصنيف موجود مسبقاً", 400)

    cursor = conn.execute(
        """
        INSERT INTO categories (user_id, name, is_default, sort_order)
        VALUES (?, ?, 0, 100)
        """,
        (user_id, clean),
    )
    conn.commit()
    return {
        "id": cursor.lastrowid,
        "name": clean,
        "is_default": False,
        "sort_order": 100,
    }


def delete_category(conn, user_id: int, category_id: int) -> None:
    """Delete a custom category owned by user_id if it is not default and has no expenses."""
    row = conn.execute(
        "SELECT id, is_default FROM categories WHERE id = ? AND user_id = ?",
        (category_id, user_id),
    ).fetchone()
    if row is None:
        raise ExpenseError("التصنيف غير موجود", 404)
    if row["is_default"]:
        raise ExpenseError("لا يمكن حذف التصنيف الأساسي", 400)

    in_use = conn.execute(
        "SELECT COUNT(*) AS cnt FROM expenses WHERE user_id = ? AND category_id = ?",
        (user_id, category_id),
    ).fetchone()
    if in_use["cnt"] > 0:
        raise ExpenseError("لا يمكن حذف تصنيف مرتبط بمصروفات قائمة", 400)

    conn.execute(
        "DELETE FROM categories WHERE id = ? AND user_id = ?",
        (category_id, user_id),
    )
    conn.commit()
