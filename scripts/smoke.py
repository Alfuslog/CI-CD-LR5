"""Smoke-тест живого стенда (используется в CD-этапе и локально).

Запуск:  python scripts/smoke.py [BASE_URL]
По умолчанию BASE_URL = http://localhost:8080 (или env SMOKE_BASE_URL).
"""
from __future__ import annotations

import os
import sys
import time
import uuid

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SMOKE_BASE_URL", "http://localhost:8080")
CUSTOMER = str(uuid.uuid4())


def key() -> str:
    return str(uuid.uuid4())


def main() -> int:
    c = httpx.Client(base_url=BASE, timeout=20)

    health = c.get("/health")
    assert health.status_code == 200, health.text
    print("health:", health.json()["status"])

    r = c.post("/api/v1/orders", json={
        "restaurantId": "8f14e45f-ea1d-4c1a-9f0b-2b7f1c3d4e5a",
        "items": [{"menuItemId": 101, "quantity": 2}, {"menuItemId": 103, "quantity": 1}],
        "deliveryAddress": {"city": "Москва", "street": "Тверская", "house": "12",
                            "lat": 55.7558, "lon": 37.6173},
        "customerPhone": "+79990001122",
        "promoCode": "WELCOME300",
        "paymentMethod": "CARD",
    }, headers={"Idempotency-Key": key(), "X-Customer-Id": CUSTOMER})
    assert r.status_code == 201, r.text
    order = r.json()
    print("create:", order["number"], order["status"])

    r = c.post("/api/v1/payments/provider/webhook", json={
        "providerEventId": key(),
        "event": "payment.succeeded",
        "payment": {"providerPaymentId": order["paymentId"], "status": "SUCCEEDED"},
    }, headers={"X-Provider-Signature": "demo-secret"})
    assert r.status_code == 200, r.text
    time.sleep(1)
    status = c.get(f"/api/v1/orders/{order['id']}").json()["status"]
    print("after pay:", status)
    assert status == "PAID"

    for action in ("accept", "ready"):
        r = c.post(f"/api/v1/orders/{order['id']}/{action}", headers={"Idempotency-Key": key()})
        assert r.status_code == 200, r.text
    time.sleep(1)
    status = c.get(f"/api/v1/orders/{order['id']}").json()["status"]
    print("after ready:", status)
    assert status == "COURIER_ASSIGNED"

    items = c.get("/api/v1/courier/assignments").json()
    assert items, "no courier assignments"
    did = items[0]["deliveryId"]
    for action in ("accept", "pickup", "complete"):
        r = c.post(f"/api/v1/courier/assignments/{did}/{action}",
                   headers={"Idempotency-Key": key()},
                   json={"deliveryCode": "4821"} if action == "complete" else None)
        assert r.status_code == 200, r.text
    time.sleep(1)
    final = c.get(f"/api/v1/orders/{order['id']}").json()["status"]
    print("final:", final)
    assert final == "DELIVERED"

    print("SMOKE OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
