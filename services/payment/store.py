"""Платежи: схема, seed и представление."""
from __future__ import annotations

from typing import Any

from ..common.db import Database
from ..common.util import money

SCHEMA = """
CREATE TABLE IF NOT EXISTS payments (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    status TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    currency TEXT NOT NULL DEFAULT 'RUB',
    method TEXT NOT NULL,
    payment_url TEXT,
    provider_payment_id TEXT UNIQUE,
    description TEXT,
    failure_reason TEXT,
    created_at TEXT NOT NULL,
    paid_at TEXT,
    expires_at TEXT
);

CREATE TABLE IF NOT EXISTS refunds (
    id TEXT PRIMARY KEY,
    payment_id TEXT NOT NULL REFERENCES payments(id),
    order_id TEXT NOT NULL,
    status TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    currency TEXT NOT NULL DEFAULT 'RUB',
    reason TEXT,
    provider_refund_id TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS provider_events (
    id TEXT PRIMARY KEY,
    received_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_payments_order ON payments(order_id);
"""


def init_db(db: Database) -> None:
    db.init(SCHEMA)


def payment_out(row: dict[str, Any]) -> dict[str, Any]:
    result = {
        "id": row["id"],
        "orderId": row["order_id"],
        "status": row["status"],
        "amount": money(row["amount_cents"], row["currency"]),
        "method": row["method"],
        "createdAt": row["created_at"],
    }
    if row["payment_url"]:
        result["paymentUrl"] = row["payment_url"]
    if row["provider_payment_id"]:
        result["providerPaymentId"] = row["provider_payment_id"]
    if row["description"]:
        result["description"] = row["description"]
    if row["failure_reason"]:
        result["failureReason"] = row["failure_reason"]
    if row["paid_at"]:
        result["paidAt"] = row["paid_at"]
    if row["expires_at"]:
        result["expiresAt"] = row["expires_at"]
    return result


def refund_out(row: dict[str, Any]) -> dict[str, Any]:
    result = {
        "id": row["id"],
        "paymentId": row["payment_id"],
        "orderId": row["order_id"],
        "status": row["status"],
        "amount": money(row["amount_cents"], row["currency"]),
        "createdAt": row["created_at"],
    }
    if row["reason"]:
        result["reason"] = row["reason"]
    if row["provider_refund_id"]:
        result["providerRefundId"] = row["provider_refund_id"]
    if row["completed_at"]:
        result["completedAt"] = row["completed_at"]
    return result
