"""Демонстрация сценариев ЛР4: happy path, отказ оплаты, нет курьера.

Запуск:  python -m services.demo
"""
from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import httpx

from .runtime import build_runtime

CUSTOMER_1 = "00000000-0000-0000-0000-000000000001"
CUSTOMER_2 = "00000000-0000-0000-0000-000000000002"
CUSTOMER_3 = "00000000-0000-0000-0000-000000000003"
RESTAURANT = "8f14e45f-ea1d-4c1a-9f0b-2b7f1c3d4e5a"


def key() -> str:
    return str(uuid.uuid4())


async def wait(runtime: Any) -> None:
    await runtime.bus.wait_idle(15)


async def create_order(
    client: httpx.AsyncClient,
    *,
    customer_id: str,
    customer_name: str,
    promo: str = "WELCOME300",
) -> dict[str, Any]:
    payload = {
        "restaurantId": RESTAURANT,
        "items": [{"menuItemId": 101, "quantity": 2}, {"menuItemId": 103, "quantity": 1}],
        "deliveryAddress": {
            "city": "Москва", "street": "Тверская", "house": "12", "apartment": "45",
            "lat": 55.7558, "lon": 37.6173,
        },
        "customerPhone": "+79990001122",
        "promoCode": promo,
        "paymentMethod": "CARD",
    }
    response = await client.post(
        "/api/v1/orders",
        json=payload,
        headers={
            "Idempotency-Key": key(),
            "X-Customer-Id": customer_id,
            "X-Customer-Name": customer_name,
        },
    )
    assert response.status_code == 201, (response.status_code, response.text)
    return response.json()


async def pay(client: httpx.AsyncClient, order: dict[str, Any], success: bool = True) -> None:
    response = await client.post(
        "/api/v1/payments/provider/webhook",
        json={
            "providerEventId": key(),
            "event": "payment.succeeded" if success else "payment.canceled",
            "payment": {
                "providerPaymentId": order["paymentId"],
                "status": "SUCCEEDED" if success else "CANCELED",
                "amount": order["amounts"]["total"],
                "capturedAt": "2026-12-05T10:45:00Z",
            },
        },
        headers={"X-Provider-Signature": "demo-secret"},
    )
    assert response.status_code == 200, (response.status_code, response.text)


async def restaurant_accept_ready(client: httpx.AsyncClient, order_id: str) -> None:
    for action in ("accept", "ready"):
        response = await client.post(
            f"/api/v1/orders/{order_id}/{action}",
            headers={"Idempotency-Key": key()},
        )
        assert response.status_code == 200, (action, response.status_code, response.text)


async def courier_deliver(client: httpx.AsyncClient, order_id: str) -> None:
    assignments = await client.get("/api/v1/courier/assignments")
    assert assignments.status_code == 200, assignments.text
    items = assignments.json()
    assert items, "Нет назначений курьеру"
    delivery_id = items[0]["deliveryId"]
    for action in ("accept", "pickup", "complete"):
        response = await client.post(
            f"/api/v1/courier/assignments/{delivery_id}/{action}",
            headers={"Idempotency-Key": key()},
            json={"deliveryCode": "4821"} if action == "complete" else None,
        )
        assert response.status_code == 200, (action, response.status_code, response.text)
    assert delivery_id


async def get_order(client: httpx.AsyncClient, order_id: str) -> dict[str, Any]:
    response = await client.get(f"/api/v1/orders/{order_id}", headers={"X-Customer-Id": CUSTOMER_1})
    assert response.status_code == 200, response.text
    return response.json()


async def happy_path(runtime: Any, client: httpx.AsyncClient) -> None:
    print("\n=== 1. Успешный сценарий ===")
    order = await create_order(client, customer_id=CUSTOMER_1, customer_name="Alexandr")
    print(f"order: {order['number']} total={order['amounts']['total']} status={order['status']}")
    await pay(client, order, success=True)
    await wait(runtime)
    paid = await get_order(client, order["id"])
    print(f"после оплаты: {paid['status']}")
    assert paid["status"] == "PAID"

    await restaurant_accept_ready(client, order["id"])
    await wait(runtime)
    assigned = await get_order(client, order["id"])
    print(f"после order.ready: {assigned['status']}")
    assert assigned["status"] == "COURIER_ASSIGNED"

    await courier_deliver(client, order["id"])
    await wait(runtime)
    delivered = await get_order(client, order["id"])
    print(f"после доставки: {delivered['status']}")
    assert delivered["status"] == "DELIVERED"

    notifications = await client.get("/api/v1/notifications")
    count = notifications.json()["totalElements"]
    print(f"уведомлений в журнале: {count}")
    assert count > 0


async def payment_failure(runtime: Any, client: httpx.AsyncClient) -> None:
    print("\n=== 2. Отказ оплаты и компенсация ===")
    used_before = runtime.dbs["order"].query_one(
        "SELECT used_count FROM promo_code WHERE code = 'WELCOME300'"
    )["used_count"]
    order = await create_order(client, customer_id=CUSTOMER_2, customer_name="Petr")
    await pay(client, order, success=False)
    await wait(runtime)
    cancelled = await get_order(client, order["id"])
    print(f"после payment.failed: {cancelled['status']}")
    assert cancelled["status"] == "CANCELLED"
    used = runtime.dbs["order"].query_one(
        "SELECT used_count FROM promo_code WHERE code = 'WELCOME300'"
    )["used_count"]
    print(f"used_count промокода после отката: {used} (было {used_before})")
    assert used == used_before


async def no_courier(runtime: Any, client: httpx.AsyncClient) -> None:
    print("\n=== 3. Нет курьера: возврат денег ===")
    await runtime.clients.request(
        "delivery", "POST", "/internal/v1/_demo/availability", json={"available": False}
    )
    used_before = runtime.dbs["order"].query_one(
        "SELECT used_count FROM promo_code WHERE code = 'WELCOME300'"
    )["used_count"]
    try:
        order = await create_order(client, customer_id=CUSTOMER_3, customer_name="Anna")
        await pay(client, order, success=True)
        await wait(runtime)
        await restaurant_accept_ready(client, order["id"])
        await wait(runtime)
        refunded = await get_order(client, order["id"])
        print(f"после delivery.assignment_failed: {refunded['status']}")
        assert refunded["status"] == "REFUNDED"
        payment = await client.get(f"/api/v1/payments/{order['paymentId']}")
        print(f"статус платежа: {payment.json()['status']}")
        assert payment.json()["status"] == "REFUNDED"
        used = runtime.dbs["order"].query_one(
            "SELECT used_count FROM promo_code WHERE code = 'WELCOME300'"
        )["used_count"]
        print(f"used_count промокода после отката: {used} (было {used_before})")
        assert used == used_before
    finally:
        await runtime.clients.request(
            "delivery", "POST", "/internal/v1/_demo/availability", json={"available": True}
        )


async def main() -> int:
    runtime = build_runtime(reset=True)
    transport = httpx.ASGITransport(app=runtime.gateway)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://gateway") as client:
            await happy_path(runtime, client)
            await payment_failure(runtime, client)
            await no_courier(runtime, client)
        print("\nВсе сценарии прошли успешно.")
        print("Данные: ./data/*.db")
        return 0
    finally:
        await runtime.aclose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

