"""Заказы: схема, промокоды и представление."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from ..common.db import Database
from ..common.util import money, new_id, now_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    number TEXT NOT NULL UNIQUE,
    customer_id TEXT NOT NULL,
    customer_name TEXT NOT NULL,
    customer_phone TEXT NOT NULL,
    restaurant_id TEXT NOT NULL,
    restaurant_name TEXT NOT NULL,
    restaurant_address TEXT NOT NULL,
    restaurant_lat REAL NOT NULL,
    restaurant_lon REAL NOT NULL,
    status TEXT NOT NULL,
    address_json TEXT NOT NULL,
    items_total_cents INTEGER NOT NULL,
    discount_cents INTEGER NOT NULL DEFAULT 0,
    delivery_fee_cents INTEGER NOT NULL DEFAULT 0,
    total_cents INTEGER NOT NULL,
    currency TEXT NOT NULL DEFAULT 'RUB',
    promo_code TEXT,
    payment_id TEXT,
    payment_url TEXT,
    delivery_id TEXT,
    cancel_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    menu_item_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    unit_price_cents INTEGER NOT NULL,
    quantity INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    comment TEXT,
    changed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS promo_code (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    discount_type TEXT NOT NULL,
    value INTEGER NOT NULL,
    min_order_total_cents INTEGER NOT NULL DEFAULT 0,
    valid_from TEXT NOT NULL,
    valid_until TEXT NOT NULL,
    usage_limit INTEGER NOT NULL,
    used_count INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS promo_usage (
    id TEXT PRIMARY KEY,
    promo_code_id TEXT NOT NULL REFERENCES promo_code(id),
    order_id TEXT NOT NULL UNIQUE REFERENCES orders(id) ON DELETE CASCADE,
    customer_id TEXT NOT NULL,
    used_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_order_items_order ON order_items(order_id);
"""

PROMO_WELCOME = "c0a80101-0000-4000-8000-000000000001"
PROMO_SAVE10 = "c0a80101-0000-4000-8000-000000000002"


def init_db(db: Database) -> None:
    db.init(SCHEMA)
    if db.query_one("SELECT 1 FROM promo_code LIMIT 1"):
        return
    db.executemany(
        "INSERT INTO promo_code (id, code, discount_type, value, min_order_total_cents, "
        "valid_from, valid_until, usage_limit, used_count, active) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 1)",
        [
            (PROMO_WELCOME, "WELCOME300", "FIXED", 30000, 100000,
             "2026-01-01T00:00:00Z", "2030-12-31T23:59:59Z", 1000),
            (PROMO_SAVE10, "SAVE10", "PERCENT", 10, 50000,
             "2026-01-01T00:00:00Z", "2030-12-31T23:59:59Z", 500),
        ],
    )


def order_out(db: Database, row: dict[str, Any]) -> dict[str, Any]:
    items = db.query_all(
        "SELECT * FROM order_items WHERE order_id = ? ORDER BY id", (row["id"],)
    )
    history = db.query_all(
        "SELECT status, changed_at, comment FROM status_history WHERE order_id = ? ORDER BY id",
        (row["id"],),
    )
    result: dict[str, Any] = {
        "id": row["id"],
        "number": row["number"],
        "customerId": row["customer_id"],
        "restaurantId": row["restaurant_id"],
        "restaurantName": row["restaurant_name"],
        "status": row["status"],
        "items": [
            {
                "menuItemId": item["menu_item_id"],
                "name": item["name"],
                "unitPrice": money(item["unit_price_cents"], row["currency"]),
                "quantity": item["quantity"],
                "totalPrice": money(item["unit_price_cents"] * item["quantity"], row["currency"]),
            }
            for item in items
        ],
        "deliveryAddress": json.loads(row["address_json"]),
        "amounts": {
            "itemsTotal": money(row["items_total_cents"], row["currency"]),
            "discount": money(row["discount_cents"], row["currency"]),
            "deliveryFee": money(row["delivery_fee_cents"], row["currency"]),
            "total": money(row["total_cents"], row["currency"]),
        },
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "expiresAt": row["expires_at"],
        "history": [
            {"status": h["status"], "changedAt": h["changed_at"], **({"comment": h["comment"]} if h["comment"] else {})}
            for h in history
        ],
    }
    for field, key in [
        ("payment_id", "paymentId"), ("payment_url", "paymentUrl"),
        ("delivery_id", "deliveryId"), ("promo_code", "promoCode"),
        ("cancel_reason", "cancelReason"),
    ]:
        if row[field]:
            result[key] = row[field]
    return result


def next_number(db: Database) -> str:
    count = db.query_one("SELECT COUNT(*) AS c FROM orders")["c"]
    return f"FD-2026-{count + 1:06d}"


def add_history(db: Database, order_id: str, status: str, comment: str | None = None) -> None:
    db.execute(
        "INSERT INTO status_history (order_id, status, comment, changed_at) VALUES (?, ?, ?, ?)",
        (order_id, status, comment, now_iso()),
    )


def set_status(
    db: Database, order_id: str, status: str, comment: str | None = None,
    **fields: Any,
) -> None:
    assignments = ["status = ?", "updated_at = ?"]
    values: list[Any] = [status, now_iso()]
    for key, value in fields.items():
        assignments.append(f"{key} = ?")
        values.append(value)
    values.append(order_id)
    db.execute(f"UPDATE orders SET {', '.join(assignments)} WHERE id = ?", values)
    add_history(db, order_id, status, comment)


def validate_promo(
    db: Database, code: str, items_total_cents: int, customer_id: str
) -> tuple[dict[str, Any], int]:
    row = db.query_one("SELECT * FROM promo_code WHERE code = ?", (code.upper(),))
    if not row or not row["active"]:
        raise_promo("Промокод не найден или отключён")
    now = now_iso()
    if now < row["valid_from"] or now > row["valid_until"]:
        raise_promo("Срок действия промокода истёк")
    if row["used_count"] >= row["usage_limit"]:
        raise_promo("Лимит использований промокода исчерпан")
    if items_total_cents < row["min_order_total_cents"]:
        raise_promo("Сумма заказа меньше минимальной для этого промокода")
    used = db.query_one(
        "SELECT 1 FROM promo_usage WHERE promo_code_id = ? AND customer_id = ?",
        (row["id"], customer_id),
    )
    if used:
        raise_promo("Промокод уже использован этим клиентом")
    if row["discount_type"] == "PERCENT":
        discount = items_total_cents * int(row["value"]) // 100
    else:
        discount = int(row["value"])
    return row, min(discount, items_total_cents)


def raise_promo(detail: str) -> None:
    from ..common.errors import ProblemException

    raise ProblemException(409, "PROMO_CODE_INVALID", "Промокод не применён", detail)


def apply_promo(db: Database, promo: dict[str, Any], order_id: str, customer_id: str) -> None:
    db.execute(
        "INSERT INTO promo_usage (id, promo_code_id, order_id, customer_id, used_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (new_id(), promo["id"], order_id, customer_id, now_iso()),
    )
    db.execute(
        "UPDATE promo_code SET used_count = used_count + 1 WHERE id = ?", (promo["id"],)
    )


def rollback_promo(db: Database, order_id: str) -> None:
    usage = db.query_one("SELECT * FROM promo_usage WHERE order_id = ?", (order_id,))
    if not usage:
        return
    db.execute("DELETE FROM promo_usage WHERE order_id = ?", (order_id,))
    db.execute(
        "UPDATE promo_code SET used_count = CASE WHEN used_count > 0 THEN used_count - 1 ELSE 0 END "
        "WHERE id = ?",
        (usage["promo_code_id"],),
    )


def is_expired(row: dict[str, Any]) -> bool:
    return now_iso() > row["expires_at"] and row["status"] == "PENDING_PAYMENT"
