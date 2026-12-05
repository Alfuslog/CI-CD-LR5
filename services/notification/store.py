"""Уведомления: схема и представление."""
from __future__ import annotations

from typing import Any

from ..common.db import Database
from ..common.util import money

SCHEMA = """
CREATE TABLE IF NOT EXISTS notifications (
    id TEXT PRIMARY KEY,
    channel TEXT NOT NULL,
    template_code TEXT NOT NULL,
    recipient_masked TEXT NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 1,
    correlation_id TEXT,
    provider_message_id TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    sent_at TEXT
);

CREATE TABLE IF NOT EXISTS templates (
    code TEXT PRIMARY KEY,
    channel TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL
);
"""

TEMPLATES = [
    ("order_created", "PUSH", "Заказ создан", "Заказ {{orderNumber}} создан и ожидает оплаты"),
    ("payment_completed", "PUSH", "Оплата прошла", "Оплата заказа прошла успешно"),
    ("payment_failed", "PUSH", "Оплата не прошла", "Попробуйте оплатить заказ ещё раз"),
    ("order_ready", "PUSH", "Заказ готов", "Ресторан передаёт заказ курьеру"),
    ("delivery_courier_assigned", "PUSH", "Курьер назначен", "Курьер уже едет в ресторан"),
    ("delivery_picked_up", "PUSH", "Курьер забрал заказ", "Ожидайте курьера"),
    ("delivery_completed", "PUSH", "Заказ доставлен", "Приятного аппетита!"),
    ("order_cancelled", "PUSH", "Заказ отменён", "Деньги вернутся на исходный способ оплаты"),
]


def init_db(db: Database) -> None:
    db.init(SCHEMA)
    db.executemany(
        "INSERT OR IGNORE INTO templates (code, channel, subject, body) VALUES (?, ?, ?, ?)",
        TEMPLATES,
    )


def notification_out(row: dict[str, Any]) -> dict[str, Any]:
    result = {
        "id": row["id"],
        "channel": row["channel"],
        "templateCode": row["template_code"],
        "recipient": {"masked": row["recipient_masked"]},
        "status": row["status"],
        "attempts": row["attempts"],
        "createdAt": row["created_at"],
    }
    if row["correlation_id"]:
        result["correlationId"] = row["correlation_id"]
    if row["provider_message_id"]:
        result["providerMessageId"] = row["provider_message_id"]
    if row["error"]:
        result["error"] = row["error"]
    if row["sent_at"]:
        result["sentAt"] = row["sent_at"]
    return result
