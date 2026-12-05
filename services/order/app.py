"""order-service: заказы, промокоды и сага."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import FastAPI, Query, Request
from pydantic import BaseModel, Field

from ..common import idempotency, processed
from ..common.errors import ProblemException, install_problem_handlers
from ..common.events import envelope
from ..common.models import CreateOrderIn
from ..common.util import as_uuid, money, new_id, now_iso, to_cents
from . import store

log = logging.getLogger("foodflow.order")

CUSTOMER_DEFAULT = "00000000-0000-0000-0000-000000000001"
DELIVERY_FEE_CENTS = 14900


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class RejectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


def create_order_app(runtime: Any) -> FastAPI:
    app = FastAPI(title="order-service", version="1.1.0")
    install_problem_handlers(app)
    db = runtime.dbs["order"]
    bus = runtime.bus
    clients = runtime.clients
    idempotency.ensure_table(db)
    processed.ensure_table(db)

    def load(order_id: str) -> dict[str, Any]:
        row = db.query_one("SELECT * FROM orders WHERE id = ?", (order_id,))
        if not row:
            raise ProblemException(404, "ORDER_NOT_FOUND", "Заказ не найден")
        return row

    def out(order_id: str) -> dict[str, Any]:
        return store.order_out(db, load(order_id))

    async def refund_order(row: dict[str, Any], reason: str) -> bool:
        if not row["payment_id"]:
            store.set_status(db, row["id"], "CANCELLED", "Оплата не была создана")
            return True
        response = await clients.request(
            "payment",
            "POST",
            f"/internal/v1/payments/{row['payment_id']}/refunds",
            json={"reason": reason},
            headers={"Idempotency-Key": f"refund:{row['id']}"},
        )
        if response.status_code == 201:
            store.set_status(db, row["id"], "REFUNDED", "Возврат выполнен")
            return True
        log.warning("Refund failed for %s: %s %s", row["id"], response.status_code, response.text)
        return False

    def publish_cancelled(row: dict[str, Any], reason: str) -> None:
        bus.publish("orders", envelope(
            "order.cancelled",
            {
                "orderId": row["id"],
                "orderNumber": row["number"],
                "status": row["status"],
                "customerId": row["customer_id"],
                "restaurantId": row["restaurant_id"],
                "reason": reason,
            },
            correlation_id=row["id"],
        ))

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "order"}

    @app.post("/api/v1/orders", status_code=201)
    async def create_order(body: CreateOrderIn, request: Request) -> dict[str, Any]:
        key = idempotency.require_key(request)
        payload = body.model_dump()
        cached = idempotency.cached(db, key, "create_order", payload)
        if cached:
            return cached[1]

        customer_id = as_uuid(request.headers.get("X-Customer-Id"), CUSTOMER_DEFAULT)
        customer_name = request.headers.get("X-Customer-Name", "Александр")

        restaurant_response = await clients.request(
            "catalog", "GET", f"/api/v1/restaurants/{body.restaurantId}"
        )
        if restaurant_response.status_code != 200:
            raise ProblemException(409, "RESTAURANT_NOT_FOUND", "Ресторан не найден или недоступен")
        restaurant = restaurant_response.json()

        validate_response = await clients.request(
            "catalog",
            "POST",
            "/internal/v1/menu/validate",
            json={
                "restaurantId": body.restaurantId,
                "items": [item.model_dump() for item in body.items],
            },
        )
        if validate_response.status_code != 200:
            raise ProblemException(
                503, "CATALOG_UNAVAILABLE", "Каталог временно недоступен",
                "Не удалось проверить состав заказа",
            )
        menu = validate_response.json()
        if not menu["valid"]:
            unavailable = ", ".join(str(item["menuItemId"]) for item in menu["unavailableItems"])
            raise ProblemException(
                409, "MENU_ITEM_UNAVAILABLE", "Позиция недоступна",
                f"Недоступные позиции: {unavailable}",
            )

        items_total = to_cents(menu["totalAmount"]["value"])
        discount = 0
        promo = None
        if body.promoCode:
            promo, discount = store.validate_promo(db, body.promoCode, items_total, customer_id)

        delivery_fee = DELIVERY_FEE_CENTS
        total = max(items_total - discount, 0) + delivery_fee
        order_id = new_id()
        number = store.next_number(db)
        now = datetime.now(timezone.utc)
        created = now.replace(microsecond=0).isoformat().replace("+00:00", "Z")
        expires = (now + timedelta(minutes=15)).replace(microsecond=0).isoformat().replace("+00:00", "Z")

        with db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO orders (
                    id, number, customer_id, customer_name, customer_phone,
                    restaurant_id, restaurant_name, restaurant_address, restaurant_lat, restaurant_lon,
                    status, address_json, items_total_cents, discount_cents, delivery_fee_cents,
                    total_cents, currency, promo_code, created_at, updated_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING_PAYMENT', ?, ?, ?, ?, ?, 'RUB', ?, ?, ?, ?)
                """,
                (
                    order_id, number, customer_id, customer_name, body.customerPhone,
                    body.restaurantId, restaurant["name"], restaurant["address"],
                    restaurant["location"]["lat"], restaurant["location"]["lon"],
                    body.deliveryAddress.model_dump_json(), items_total, discount, delivery_fee,
                    total, body.promoCode.upper() if body.promoCode else None,
                    created, created, expires,
                ),
            )
            for item in menu["items"]:
                if not item["available"]:
                    continue
                conn.execute(
                    "INSERT INTO order_items (order_id, menu_item_id, name, unit_price_cents, quantity) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (order_id, item["menuItemId"], item["name"],
                     to_cents(item["unitPrice"]["value"]), item["quantity"]),
                )
            conn.execute(
                "INSERT INTO status_history (order_id, status, comment, changed_at) VALUES (?, ?, ?, ?)",
                (order_id, "PENDING_PAYMENT", "Заказ создан", created),
            )
            if promo:
                conn.execute(
                    "INSERT INTO promo_usage (id, promo_code_id, order_id, customer_id, used_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (new_id(), promo["id"], order_id, customer_id, created),
                )
                conn.execute(
                    "UPDATE promo_code SET used_count = used_count + 1 WHERE id = ?", (promo["id"],)
                )

        payment_response = await clients.request(
            "payment",
            "POST",
            "/internal/v1/payments",
            json={
                "orderId": order_id,
                "amount": {"value": round(total / 100, 2), "currency": "RUB"},
                "method": body.paymentMethod,
                "description": f"Заказ {number}",
                "returnUrl": f"https://foodflow.local/orders/{order_id}",
            },
            headers={"Idempotency-Key": f"pay:{order_id}"},
        )
        if payment_response.status_code != 201:
            store.set_status(db, order_id, "CANCELLED", "Платёж не создан")
            store.rollback_promo(db, order_id)
            raise ProblemException(
                503, "PAYMENT_UNAVAILABLE", "Платёж временно недоступен",
                "Не удалось создать платёж, заказ отменён",
            )
        payment = payment_response.json()
        db.execute(
            "UPDATE orders SET payment_id = ?, payment_url = ?, updated_at = ? WHERE id = ?",
            (payment["id"], payment.get("paymentUrl"), now_iso(), order_id),
        )
        bus.publish("orders", envelope(
            "order.created",
            {
                "orderId": order_id,
                "orderNumber": number,
                "status": "PENDING_PAYMENT",
                "customerId": customer_id,
                "restaurantId": body.restaurantId,
                "amount": money(total, "RUB"),
            },
            correlation_id=order_id,
        ))
        result = out(order_id)
        idempotency.store(db, key, "create_order", payload, 201, result, created)
        return result

    @app.get("/api/v1/orders")
    def list_orders(
        request: Request,
        status: str | None = None,
        page: int = Query(0, ge=0),
        size: int = Query(20, ge=1, le=100),
    ) -> dict[str, Any]:
        customer_id = request.headers.get("X-Customer-Id")
        clauses = ["1 = 1"]
        params: list[Any] = []
        if customer_id:
            clauses.append("customer_id = ?")
            params.append(as_uuid(customer_id, CUSTOMER_DEFAULT))
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = " AND ".join(clauses)
        total = db.query_one(f"SELECT COUNT(*) AS c FROM orders WHERE {where}", params)["c"]
        rows = db.query_all(
            f"SELECT * FROM orders WHERE {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
            [*params, size, page * size],
        )
        return {
            "items": [store.order_out(db, row) for row in rows],
            "page": page,
            "size": size,
            "totalElements": total,
            "totalPages": (total + size - 1) // size,
        }

    @app.get("/api/v1/orders/{order_id}")
    def get_order(order_id: str) -> dict[str, Any]:
        return out(order_id)

    @app.post("/api/v1/orders/{order_id}/cancel")
    async def cancel_order(order_id: str, body: CancelIn, request: Request) -> dict[str, Any]:
        idempotency.require_key(request)
        row = load(order_id)
        if row["status"] in {"CANCELLED", "REFUNDED"}:
            return store.order_out(db, row)
        if row["status"] == "PENDING_PAYMENT":
            store.set_status(db, order_id, "CANCELLED", body.reason,
                             cancel_reason=body.reason)
            store.rollback_promo(db, order_id)
            publish_cancelled(load(order_id), body.reason)
            return out(order_id)
        if row["status"] in {"PAID", "ACCEPTED"}:
            store.set_status(db, order_id, "REFUNDING", body.reason,
                             cancel_reason=body.reason)
            await refund_order(load(order_id), "ORDER_CANCELLED")
            store.rollback_promo(db, order_id)
            publish_cancelled(load(order_id), body.reason)
            return out(order_id)
        raise ProblemException(409, "ORDER_NOT_CANCELLABLE", "Заказ нельзя отменить",
                               f"Текущий статус: {row['status']}")

    @app.post("/api/v1/orders/{order_id}/accept")
    def accept_order(order_id: str, request: Request) -> dict[str, Any]:
        idempotency.require_key(request)
        row = load(order_id)
        if row["status"] == "ACCEPTED":
            return store.order_out(db, row)
        if row["status"] != "PAID":
            raise ProblemException(409, "ORDER_INVALID_STATE", "Нельзя принять заказ",
                                   f"Текущий статус: {row['status']}")
        store.set_status(db, order_id, "ACCEPTED", "Принят рестораном")
        bus.publish("orders", envelope(
            "order.accepted",
            {
                "orderId": order_id, "orderNumber": row["number"], "status": "ACCEPTED",
                "customerId": row["customer_id"], "restaurantId": row["restaurant_id"],
            },
            correlation_id=order_id,
        ))
        return out(order_id)

    @app.post("/api/v1/orders/{order_id}/reject")
    async def reject_order(order_id: str, body: RejectIn, request: Request) -> dict[str, Any]:
        idempotency.require_key(request)
        row = load(order_id)
        if row["status"] in {"CANCELLED", "REFUNDED"}:
            return store.order_out(db, row)
        if row["status"] == "PENDING_PAYMENT":
            store.set_status(db, order_id, "CANCELLED", body.reason, cancel_reason=body.reason)
        elif row["status"] == "PAID":
            store.set_status(db, order_id, "REFUNDING", body.reason, cancel_reason=body.reason)
            await refund_order(load(order_id), "RESTAURANT_REJECTED")
        else:
            raise ProblemException(409, "ORDER_INVALID_STATE", "Нельзя отклонить заказ",
                                   f"Текущий статус: {row['status']}")
        store.rollback_promo(db, order_id)
        bus.publish("orders", envelope(
            "order.rejected",
            {
                "orderId": order_id, "orderNumber": row["number"], "status": load(order_id)["status"],
                "customerId": row["customer_id"], "restaurantId": row["restaurant_id"],
                "reason": body.reason,
            },
            correlation_id=order_id,
        ))
        publish_cancelled(load(order_id), body.reason)
        return out(order_id)

    @app.post("/api/v1/orders/{order_id}/ready")
    def ready_order(order_id: str, request: Request) -> dict[str, Any]:
        idempotency.require_key(request)
        row = load(order_id)
        if row["status"] == "READY":
            return store.order_out(db, row)
        if row["status"] != "ACCEPTED":
            raise ProblemException(409, "ORDER_INVALID_STATE", "Заказ не готов к выдаче",
                                   f"Текущий статус: {row['status']}")
        store.set_status(db, order_id, "READY", "Готов к выдаче")
        bus.publish("orders", envelope(
            "order.ready",
            {
                "orderId": order_id, "orderNumber": row["number"], "status": "READY",
                "customerId": row["customer_id"], "restaurantId": row["restaurant_id"],
                "amount": money(row["total_cents"], row["currency"]),
            },
            correlation_id=order_id,
        ))
        return out(order_id)

    @app.get("/internal/v1/orders/{order_id}/pickup")
    def pickup(order_id: str) -> dict[str, Any]:
        row = load(order_id)
        if row["status"] not in {"READY", "COURIER_ASSIGNED"}:
            raise ProblemException(409, "ORDER_NOT_READY", "Заказ ещё не готов к выдаче",
                                   f"Текущий статус: {row['status']}")
        items = db.query_all("SELECT * FROM order_items WHERE order_id = ?", (order_id,))
        summary = ", ".join(f"{item['quantity']} × {item['name']}" for item in items)
        address = store.order_out(db, row)["deliveryAddress"]
        return {
            "orderId": row["id"],
            "restaurant": {
                "name": row["restaurant_name"],
                "address": row["restaurant_address"],
                "lat": row["restaurant_lat"],
                "lon": row["restaurant_lon"],
                "contactPhone": "+74950000000",
            },
            "customer": {"name": row["customer_name"], "phone": row["customer_phone"]},
            "deliveryAddress": address,
            "itemsSummary": summary,
            "readyAt": row["updated_at"],
            "amount": money(row["total_cents"], row["currency"]),
        }

    async def on_payment(event: dict[str, Any]) -> None:
        event_id = event["eventId"]
        if processed.is_processed(db, event_id, "order"):
            return
        payload = event["payload"]
        row = db.query_one("SELECT * FROM orders WHERE id = ?", (payload["orderId"],))
        if row:
            if event["eventType"] == "payment.completed":
                if row["status"] == "PENDING_PAYMENT":
                    store.set_status(db, row["id"], "PAID", "Оплата прошла")
                elif row["status"] in {"CANCELLED", "REFUNDED"}:
                    await refund_order(row, "ORDER_CANCELLED")
            elif event["eventType"] == "payment.failed":
                if row["status"] == "PENDING_PAYMENT":
                    store.set_status(db, row["id"], "CANCELLED", "Оплата отклонена")
                    store.rollback_promo(db, row["id"])
                    publish_cancelled(load(row["id"]), "PAYMENT_FAILED")
            elif event["eventType"] == "payment.refunded":
                if row["status"] == "REFUNDING":
                    store.set_status(db, row["id"], "REFUNDED", "Возврат выполнен")
        processed.mark_processed(db, event_id, "order")

    async def on_delivery(event: dict[str, Any]) -> None:
        event_id = event["eventId"]
        if processed.is_processed(db, event_id, "order"):
            return
        payload = event["payload"]
        row = db.query_one("SELECT * FROM orders WHERE id = ?", (payload["orderId"],))
        if row:
            event_type = event["eventType"]
            if event_type == "delivery.courier_assigned":
                if row["status"] in {"PAID", "ACCEPTED", "READY"}:
                    store.set_status(db, row["id"], "COURIER_ASSIGNED", "Курьер назначен",
                                     delivery_id=payload.get("deliveryId"))
            elif event_type == "delivery.picked_up":
                if row["status"] == "COURIER_ASSIGNED":
                    store.add_history(db, row["id"], "COURIER_ASSIGNED", "Курьер забрал заказ")
            elif event_type == "delivery.completed":
                if row["status"] != "DELIVERED":
                    store.set_status(db, row["id"], "DELIVERED", "Доставлен")
                    bus.publish("orders", envelope(
                        "order.completed",
                        {
                            "orderId": row["id"], "orderNumber": row["number"], "status": "DELIVERED",
                            "customerId": row["customer_id"], "restaurantId": row["restaurant_id"],
                            "amount": money(row["total_cents"], row["currency"]),
                        },
                        correlation_id=row["id"],
                    ))
            elif event_type in {"delivery.failed", "delivery.assignment_failed"}:
                if row["status"] not in {"REFUNDED", "REFUNDING", "DELIVERED", "CANCELLED"}:
                    store.set_status(db, row["id"], "REFUNDING", "Доставка не удалась")
                    await refund_order(load(row["id"]), "DELIVERY_FAILED")
                    store.rollback_promo(db, row["id"])
                    publish_cancelled(load(row["id"]), "DELIVERY_FAILED")
        processed.mark_processed(db, event_id, "order")

    bus.subscribe("payments", on_payment)
    bus.subscribe("deliveries", on_delivery)
    return app
