from __future__ import annotations

from tests.helpers import CUSTOMER, accept_ready, create_order, deliver, pay


async def test_happy_path(client, runtime):
    created = await create_order(client)
    assert created.status_code == 201, created.text
    order = created.json()
    assert order["status"] == "PENDING_PAYMENT"
    assert order["amounts"]["discount"]["value"] == 300.0

    assert (await pay(client, order, success=True)).status_code == 200
    await runtime.bus.wait_idle(10)
    paid = (await client.get(f"/api/v1/orders/{order['id']}")).json()
    assert paid["status"] == "PAID"

    await accept_ready(client, order["id"])
    await runtime.bus.wait_idle(10)
    assigned = (await client.get(f"/api/v1/orders/{order['id']}")).json()
    assert assigned["status"] == "COURIER_ASSIGNED"
    assert assigned["deliveryId"]

    await deliver(client)
    await runtime.bus.wait_idle(10)
    delivered = (await client.get(f"/api/v1/orders/{order['id']}")).json()
    assert delivered["status"] == "DELIVERED"

    notifications = (await client.get("/api/v1/notifications")).json()
    assert notifications["totalElements"] > 0


async def test_idempotency_key_returns_same_order(client):
    idem = "11111111-1111-4111-8111-111111111111"
    first = await create_order(client, idempotency_key=idem)
    second = await create_order(client, idempotency_key=idem)
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]

    conflict = await create_order(client, idempotency_key=idem, quantity=3)
    assert conflict.status_code == 409
    assert conflict.headers["content-type"].startswith("application/problem+json")
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_REUSED"


async def test_idempotency_key_required(client):
    response = await client.post("/api/v1/orders", json={
        "restaurantId": "8f14e45f-ea1d-4c1a-9f0b-2b7f1c3d4e5a",
        "items": [{"menuItemId": 101, "quantity": 1}],
        "deliveryAddress": {"city": "Москва", "street": "Тверская", "house": "12",
                            "lat": 55.75, "lon": 37.61},
        "customerPhone": "+79990001122",
        "paymentMethod": "CARD",
    })
    assert response.status_code == 400
    assert response.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"
    assert response.headers["content-type"].startswith("application/problem+json")


async def test_payment_failure_compensates(client, runtime):
    created = await create_order(client)
    order = created.json()
    used_before = runtime.dbs["order"].query_one(
        "SELECT used_count FROM promo_code WHERE code = 'WELCOME300'"
    )["used_count"]
    assert used_before == 1

    assert (await pay(client, order, success=False)).status_code == 200
    await runtime.bus.wait_idle(10)

    cancelled = (await client.get(f"/api/v1/orders/{order['id']}")).json()
    assert cancelled["status"] == "CANCELLED"
    used_after = runtime.dbs["order"].query_one(
        "SELECT used_count FROM promo_code WHERE code = 'WELCOME300'"
    )["used_count"]
    assert used_after == 0


async def test_no_courier_refunds_order(client, runtime):
    await runtime.clients.request(
        "delivery", "POST", "/internal/v1/_demo/availability", json={"available": False}
    )
    created = await create_order(client, customer="00000000-0000-0000-0000-000000000002")
    order = created.json()
    await pay(client, order, success=True)
    await runtime.bus.wait_idle(10)
    await accept_ready(client, order["id"])
    await runtime.bus.wait_idle(10)

    refunded = (await client.get(f"/api/v1/orders/{order['id']}")).json()
    assert refunded["status"] == "REFUNDED"

    payment = (await client.get(f"/api/v1/payments/{order['paymentId']}")).json()
    assert payment["status"] == "REFUNDED"


async def test_menu_item_stop_list_blocks_order(client, runtime):
    await runtime.clients.request(
        "catalog", "POST", "/internal/v1/_demo/stop-list",
        json={"menuItemId": 101, "available": False},
    )
    response = await create_order(client)
    assert response.status_code == 409
    assert response.json()["code"] == "MENU_ITEM_UNAVAILABLE"


async def test_internal_endpoints_not_exposed_by_gateway(client):
    response = await client.get("/internal/v1/orders/any/pickup")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")

