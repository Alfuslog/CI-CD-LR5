from __future__ import annotations

import uuid
from typing import Any

import httpx

RESTAURANT = "8f14e45f-ea1d-4c1a-9f0b-2b7f1c3d4e5a"
CUSTOMER = "00000000-0000-0000-0000-000000000001"


def key() -> str:
    return str(uuid.uuid4())


def order_body(quantity: int = 2) -> dict[str, Any]:
    return {
        "restaurantId": RESTAURANT,
        "items": [{"menuItemId": 101, "quantity": quantity}],
        "deliveryAddress": {
            "city": "Москва", "street": "Тверская", "house": "12",
            "lat": 55.7558, "lon": 37.6173,
        },
        "customerPhone": "+79990001122",
        "promoCode": "WELCOME300",
        "paymentMethod": "CARD",
    }


async def create_order(
    client: httpx.AsyncClient,
    *,
    idempotency_key: str | None = None,
    quantity: int = 2,
    customer: str = CUSTOMER,
) -> httpx.Response:
    return await client.post(
        "/api/v1/orders",
        json=order_body(quantity),
        headers={
            "Idempotency-Key": idempotency_key or key(),
            "X-Customer-Id": customer,
            "X-Customer-Name": "Test",
        },
    )


async def pay(
    client: httpx.AsyncClient, order: dict[str, Any], success: bool = True
) -> httpx.Response:
    return await client.post(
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


async def accept_ready(client: httpx.AsyncClient, order_id: str) -> None:
    for action in ("accept", "ready"):
        response = await client.post(
            f"/api/v1/orders/{order_id}/{action}",
            headers={"Idempotency-Key": key()},
        )
        assert response.status_code == 200, response.text


async def deliver(client: httpx.AsyncClient) -> None:
    assignments = (await client.get("/api/v1/courier/assignments")).json()
    assert assignments
    delivery_id = assignments[0]["deliveryId"]
    for action in ("accept", "pickup", "complete"):
        response = await client.post(
            f"/api/v1/courier/assignments/{delivery_id}/{action}",
            headers={"Idempotency-Key": key()},
            json={"deliveryCode": "4821"} if action == "complete" else None,
        )
        assert response.status_code == 200, response.text

