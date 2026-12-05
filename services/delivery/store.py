"""Доставка: схема, курьеры и представление."""
from __future__ import annotations

import json
from typing import Any

from ..common.db import Database
from ..common.util import money, now_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS couriers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    rating REAL NOT NULL DEFAULT 0,
    vehicle TEXT NOT NULL,
    available INTEGER NOT NULL DEFAULT 1,
    lat REAL,
    lon REAL
);

CREATE TABLE IF NOT EXISTS deliveries (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL UNIQUE,
    restaurant_id TEXT NOT NULL,
    status TEXT NOT NULL,
    courier_id TEXT REFERENCES couriers(id),
    eta_minutes INTEGER,
    restaurant_json TEXT NOT NULL,
    customer_json TEXT NOT NULL,
    address_json TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    currency TEXT NOT NULL DEFAULT 'RUB',
    pickup_at TEXT,
    delivered_at TEXT,
    failure_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    accepted_at TEXT
);

CREATE TABLE IF NOT EXISTS tracking_points (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    delivery_id TEXT NOT NULL REFERENCES deliveries(id) ON DELETE CASCADE,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    captured_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_deliveries_courier ON deliveries(courier_id);
CREATE INDEX IF NOT EXISTS idx_tracking_delivery ON tracking_points(delivery_id);
"""

COURIER_1 = "11111111-1111-4111-8111-111111111111"
COURIER_2 = "22222222-2222-4222-8222-222222222222"


def init_db(db: Database) -> None:
    db.init(SCHEMA)
    if db.query_one("SELECT 1 FROM couriers LIMIT 1"):
        return
    db.executemany(
        "INSERT INTO couriers (id, name, phone, rating, vehicle, available, lat, lon) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (COURIER_1, "Иван", "+79990002233", 4.9, "BIKE", 1, 55.7601, 37.6184),
            (COURIER_2, "Мария", "+79990004455", 4.8, "WALK", 1, 55.7520, 37.5920),
        ],
    )


def delivery_out(db: Database, row: dict[str, Any]) -> dict[str, Any]:
    courier = None
    if row["courier_id"]:
        courier_row = db.query_one("SELECT * FROM couriers WHERE id = ?", (row["courier_id"],))
        if courier_row:
            courier = {
                "id": courier_row["id"],
                "name": courier_row["name"],
                "phone": courier_row["phone"],
                "rating": courier_row["rating"],
                "vehicle": courier_row["vehicle"],
            }
    result = {
        "id": row["id"],
        "orderId": row["order_id"],
        "restaurantId": row["restaurant_id"],
        "status": row["status"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }
    if courier:
        result["courier"] = courier
    if row["eta_minutes"] is not None:
        result["etaMinutes"] = row["eta_minutes"]
    if row["pickup_at"]:
        result["pickupAt"] = row["pickup_at"]
    if row["delivered_at"]:
        result["deliveredAt"] = row["delivered_at"]
    if row["failure_reason"]:
        result["failureReason"] = row["failure_reason"]
    return result


def assignment_out(db: Database, row: dict[str, Any]) -> dict[str, Any]:
    courier = None
    if row["courier_id"]:
        courier_row = db.query_one("SELECT * FROM couriers WHERE id = ?", (row["courier_id"],))
        if courier_row:
            courier = {
                "id": courier_row["id"],
                "name": courier_row["name"],
                "phone": courier_row["phone"],
                "rating": courier_row["rating"],
                "vehicle": courier_row["vehicle"],
                "currentPoint": {"lat": courier_row["lat"], "lon": courier_row["lon"]},
            }
    result = {
        "deliveryId": row["id"],
        "orderId": row["order_id"],
        "status": row["status"],
        "courierId": row["courier_id"],
        "restaurant": json.loads(row["restaurant_json"]),
        "deliveryAddress": json.loads(row["address_json"]),
        "customerPhone": json.loads(row["customer_json"]).get("phone"),
        "amount": money(row["amount_cents"], row["currency"]),
    }
    if courier:
        result["courier"] = courier
    if row["accepted_at"]:
        result["acceptedAt"] = row["accepted_at"]
    if row["pickup_at"]:
        result["pickedUpAt"] = row["pickup_at"]
    return result


def create_delivery_row(
    db: Database,
    *,
    delivery_id: str,
    order_id: str,
    restaurant_id: str,
    status: str,
    restaurant: dict[str, Any],
    customer: dict[str, Any],
    address: dict[str, Any],
    amount_cents: int,
    currency: str,
    courier_id: str | None = None,
    eta_minutes: int | None = None,
    failure_reason: str | None = None,
) -> dict[str, Any]:
    now = now_iso()
    db.execute(
        """
        INSERT INTO deliveries (id, order_id, restaurant_id, status, courier_id, eta_minutes,
            restaurant_json, customer_json, address_json, amount_cents, currency,
            failure_reason, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            delivery_id, order_id, restaurant_id, status, courier_id, eta_minutes,
            json.dumps(restaurant, ensure_ascii=False), json.dumps(customer, ensure_ascii=False),
            json.dumps(address, ensure_ascii=False), amount_cents, currency,
            failure_reason, now, now,
        ),
    )
    return db.query_one("SELECT * FROM deliveries WHERE id = ?", (delivery_id,))
