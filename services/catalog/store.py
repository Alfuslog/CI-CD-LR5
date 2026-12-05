"""Каталог: схема, seed и доступ к данным."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..common.db import Database
from ..common.util import from_cents, money, now_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS restaurants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    city TEXT NOT NULL,
    address TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    rating REAL NOT NULL DEFAULT 0,
    review_count INTEGER NOT NULL DEFAULT 0,
    cuisines_json TEXT NOT NULL DEFAULT '[]',
    open_now INTEGER NOT NULL DEFAULT 1,
    delivery_fee_cents INTEGER NOT NULL DEFAULT 0,
    min_order_cents INTEGER NOT NULL DEFAULT 0,
    eta_minutes INTEGER NOT NULL DEFAULT 30,
    image_url TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS menu_items (
    id INTEGER PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT,
    price_cents INTEGER NOT NULL,
    currency TEXT NOT NULL DEFAULT 'RUB',
    weight_gram INTEGER,
    available INTEGER NOT NULL DEFAULT 1,
    unavailable_reason TEXT
);

CREATE INDEX IF NOT EXISTS idx_restaurants_city ON restaurants(city);
CREATE INDEX IF NOT EXISTS idx_menu_restaurant ON menu_items(restaurant_id);
"""

RESTAURANT_1 = "8f14e45f-ea1d-4c1a-9f0b-2b7f1c3d4e5a"
RESTAURANT_2 = "b3a1c7d2-4e5f-4a6b-8c9d-0e1f2a3b4c5d"

SEED_RESTAURANTS = [
    (RESTAURANT_1, "Паста и точка", "Домашняя итальянская кухня", "Москва",
     "ул. Тверская, 12", 55.7642, 37.6055, 4.7, 128, ["italian", "european"], 1,
     14900, 50000, 35, "https://cdn.foodflow.example/restaurants/pasta.jpg"),
    (RESTAURANT_2, "Суши-Маркет", "Роллы и сеты на каждый день", "Москва",
     "ул. Арбат, 4", 55.7520, 37.5920, 4.5, 87, ["japanese", "asian"], 1,
     9900, 70000, 40, "https://cdn.foodflow.example/restaurants/sushi.jpg"),
]

SEED_ITEMS = [
    (101, RESTAURANT_1, "Паста", "Карбонара",
     "Спагетти, гуанчале, пекорино, яйцо", 59000, "RUB", 320, 1, None),
    (102, RESTAURANT_1, "Паста", "Болоньезе",
     "Спагетти, говяжий фарш, томатный соус", 54000, "RUB", 340, 1, None),
    (103, RESTAURANT_1, "Десерты", "Тирамису",
     "Маскарпоне, эспрессо, савоярди", 32000, "RUB", 150, 1, None),
    (201, RESTAURANT_2, "Роллы", "Филадельфия",
     "Лосось, сливочный сыр, огурец", 45000, "RUB", 250, 1, None),
    (202, RESTAURANT_2, "Роллы", "Калифорния",
     "Краб, авокадо, огурец, икра тобико", 39000, "RUB", 230, 1, None),
]


def init_db(db: Database) -> None:
    db.init(SCHEMA)
    if db.query_one("SELECT 1 FROM restaurants LIMIT 1"):
        return
    now = now_iso()
    db.executemany(
        "INSERT INTO restaurants (id, name, description, city, address, lat, lon, rating, "
        "review_count, cuisines_json, open_now, delivery_fee_cents, min_order_cents, "
        "eta_minutes, image_url, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (*row[:9], json.dumps(row[9], ensure_ascii=False), *row[10:], now)
            for row in SEED_RESTAURANTS
        ],
    )
    db.executemany(
        "INSERT INTO menu_items (id, restaurant_id, category, name, description, price_cents, "
        "currency, weight_gram, available, unavailable_reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        SEED_ITEMS,
    )


def restaurant_out(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "city": row["city"],
        "address": row["address"],
        "location": {"lat": row["lat"], "lon": row["lon"]},
        "rating": row["rating"],
        "reviewCount": row["review_count"],
        "cuisines": json.loads(row["cuisines_json"]),
        "openNow": bool(row["open_now"]),
        "deliveryFee": money(row["delivery_fee_cents"], "RUB"),
        "minOrder": money(row["min_order_cents"], "RUB"),
        "estimatedDeliveryMinutes": row["eta_minutes"],
        "imageUrl": row["image_url"],
        "updatedAt": row["updated_at"],
    }


def menu_item_out(row: dict[str, Any]) -> dict[str, Any]:
    item = {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "price": money(row["price_cents"], row["currency"]),
        "weightGram": row["weight_gram"],
        "available": bool(row["available"]),
    }
    if row["unavailable_reason"]:
        item["unavailableReason"] = row["unavailable_reason"]
    return item


def menu_out(restaurant: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    categories: list[dict[str, Any]] = []
    by_name: dict[str, dict[str, Any]] = {}
    for row in items:
        category = row["category"]
        if category not in by_name:
            by_name[category] = {
                "id": len(categories) + 1,
                "name": category,
                "sortOrder": len(categories) + 1,
                "items": [],
            }
            categories.append(by_name[category])
        by_name[category]["items"].append(menu_item_out(row))
    return {
        "restaurantId": restaurant["id"],
        "currency": "RUB",
        "updatedAt": restaurant["updated_at"],
        "categories": categories,
    }


def reset_seed(db: Database) -> None:
    db.execute("DELETE FROM menu_items")
    db.execute("DELETE FROM restaurants")
    init_db(db)
