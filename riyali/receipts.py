"""Isolated per-user receipt image storage and validation."""

import os
import secrets
from typing import Optional, Tuple

from riyali.expenses import ExpenseError

MAX_RECEIPT_BYTES = 5 * 1024 * 1024  # 5 MB

_EXT_TO_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".webp": "image/webp",
}


def detect_image_format(data: bytes) -> Tuple[str, str]:
    """Validate PNG, JPEG, or WebP magic bytes and return (extension, mime_type)."""
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png", "image/png"
    if len(data) >= 3 and data[:3] == b"\xff\xd8\xff":
        return ".jpg", "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp", "image/webp"
    raise ExpenseError("نوع الصورة غير مدعوم (المسموح: PNG أو JPEG أو WebP)", 400)


def _safe_resolve_path(receipts_dir: str, rel_path: str) -> str:
    root = os.path.abspath(receipts_dir)
    target = os.path.abspath(os.path.join(root, rel_path))
    if not (target == root or target.startswith(root + os.sep)):
        raise ExpenseError("مسار الفاتورة غير صالح", 400)
    return target


def remove_receipt_file(receipts_dir: str, rel_path: Optional[str]) -> None:
    """Remove a receipt file from disk if it exists."""
    if not rel_path:
        return
    try:
        target = _safe_resolve_path(receipts_dir, rel_path)
        if os.path.isfile(target):
            os.remove(target)
    except (OSError, ExpenseError):
        pass


def save_receipt(
    conn,
    receipts_dir: str,
    user_id: int,
    expense_id: int,
    image_bytes: bytes,
) -> dict:
    """Validate and store a receipt image for an expense owned by user_id."""
    if not image_bytes:
        raise ExpenseError("ملف الفاتورة فارغ", 400)
    if len(image_bytes) > MAX_RECEIPT_BYTES:
        raise ExpenseError("حجم الفاتورة يتجاوز الحد المسموح (5 ميجابايت)", 400)

    ext, mime_type = detect_image_format(image_bytes)

    row = conn.execute(
        "SELECT id, receipt_path FROM expenses WHERE id = ? AND user_id = ?",
        (expense_id, user_id),
    ).fetchone()
    if row is None:
        raise ExpenseError("المصروف غير موجود", 404)

    user_dir_name = f"user_{user_id}"
    user_dir = os.path.join(os.path.abspath(receipts_dir), user_dir_name)
    os.makedirs(user_dir, exist_ok=True)

    filename = f"expense_{expense_id}_{secrets.token_hex(6)}{ext}"
    rel_path = f"{user_dir_name}/{filename}"
    abs_path = _safe_resolve_path(receipts_dir, rel_path)

    with open(abs_path, "wb") as handle:
        handle.write(image_bytes)

    old_path = row["receipt_path"]
    conn.execute(
        "UPDATE expenses SET receipt_path = ? WHERE id = ? AND user_id = ?",
        (rel_path, expense_id, user_id),
    )
    conn.commit()

    if old_path and old_path != rel_path:
        remove_receipt_file(receipts_dir, old_path)

    return {
        "ok": True,
        "expense_id": expense_id,
        "receipt_url": f"/api/receipts/{expense_id}",
        "mime_type": mime_type,
    }


def delete_receipt(conn, receipts_dir: str, user_id: int, expense_id: int) -> None:
    """Delete the receipt image for an expense owned by user_id."""
    row = conn.execute(
        "SELECT id, receipt_path FROM expenses WHERE id = ? AND user_id = ?",
        (expense_id, user_id),
    ).fetchone()
    if row is None:
        raise ExpenseError("المصروف غير موجود", 404)

    old_path = row["receipt_path"]
    conn.execute(
        "UPDATE expenses SET receipt_path = NULL WHERE id = ? AND user_id = ?",
        (expense_id, user_id),
    )
    conn.commit()
    remove_receipt_file(receipts_dir, old_path)


def get_receipt_file(
    conn,
    receipts_dir: str,
    user_id: int,
    expense_id: int,
) -> Tuple[str, str]:
    """Return (abs_path, mime_type) for a receipt owned by user_id."""
    row = conn.execute(
        "SELECT receipt_path FROM expenses WHERE id = ? AND user_id = ?",
        (expense_id, user_id),
    ).fetchone()
    if row is None or not row["receipt_path"]:
        raise ExpenseError("الفاتورة غير موجودة", 404)

    abs_path = _safe_resolve_path(receipts_dir, row["receipt_path"])
    if not os.path.isfile(abs_path):
        raise ExpenseError("الفاتورة غير موجودة", 404)

    _, ext = os.path.splitext(abs_path.lower())
    mime_type = _EXT_TO_MIME.get(ext, "application/octet-stream")
    return abs_path, mime_type
