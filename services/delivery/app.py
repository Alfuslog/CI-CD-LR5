"""delivery-service: назначение курьера, трекинг и подтверждения."""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Query, Request
from pydantic import BaseModel, Field

from ..common import idempotency, processed
from ..common.errors import ProblemException, install_problem_handlers
from ..common.events import envelope
from ..common.models import AddressIn, MoneyIn
from ..common.util import new_id, now_iso, to_cents
from . import store

COURIER_DEFAULT = store.COURIER_1


class RestaurantIn(BaseModel):
    name: str
    address: str
    lat: float
    lon: float
    contactPhone: str | None = None


class CustomerIn(BaseModel):
    name: str
    phone: str


class CreateDeliveryIn(BaseModel):
    orderId: str
    restaurantId: str
    restaurant: RestaurantIn
    customer: CustomerIn
    deliveryAddress: AddressIn
    readyAt: str | None = None
    amount: MoneyIn


class LocationIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    accuracyM: float | None = None
    capturedAt: str | None = None


class CompleteIn(BaseModel):
    deliveryCode: str | None = None
    comment: str | None = Field(default=None, max_length=500)


class AvailabilityIn(BaseModel):
    available: bool


def create_delivery_app(runtime: Any) -> FastAPI:
    app = FastAPI(title="delivery-service", version="1.1.0")
    install_problem_handlers(app)
    db = runtime.dbs["delivery"]
    bus = runtime.bus
    clients = runtime.clients
    idempotency.ensure_table(db)
    processed.ensure_table(db)

    def load(delivery_id: str) -> dict[str, Any]:
        row = db.query_one("SELECT * FROM deliveries WHERE id = ?", (delivery_id,))
        if not row:
            raise ProblemException(404, "DELIVERY_NOT_FOUND", "Доставка не найдена")
        return row

    def active_courier_delivery(courier_id: str) -> dict[str, Any] | None:
        return db.query_one(
            "SELECT * FROM deliveries WHERE courier_id = ? AND status IN ('ASSIGNED', 'PICKED_UP') "
            "ORDER BY created_at DESC LIMIT 1",
            (courier_id,),
        )

    def publish(event_type: str, row: dict[str, Any], **extra: Any) -> None:
        payload = {
            "deliveryId": row["id"],
            "orderId": row["order_id"],
            "status": row["status"],
            "courierId": row["courier_id"],
            "etaMinutes": row["eta_minutes"],
        }
        payload.update({k: v for k, v in extra.items() if v is not None})
        bus.publish("deliveries", envelope(event_type, payload, correlation_id=row["order_id"]))

    def insert_from_pickup(order_id: str, data: dict[str, Any]) -> dict[str, Any]:
        courier = db.query_one("SELECT * FROM couriers WHERE available = 1 ORDER BY rating DESC LIMIT 1")
        amount_cents = to_cents(data["amount"]["value"])
        delivery_id = new_id()
        if not courier:
            row = store.create_delivery_row(
                db, delivery_id=delivery_id, order_id=order_id,
                restaurant_id=data["restaurant"].get("id", data.get("restaurantId", "unknown")),
                status="FAILED", restaurant=data["restaurant"], customer=data["customer"],
                address=data["deliveryAddress"], amount_cents=amount_cents, currency="RUB",
                failure_reason="NO_COURIER",
            )
            publish("delivery.assignment_failed", row, reason="NO_COURIER")
            return row
        db.execute("UPDATE couriers SET available = 0 WHERE id = ?", (courier["id"],))
        row = store.create_delivery_row(
            db, delivery_id=delivery_id, order_id=order_id,
            restaurant_id=data["restaurant"].get("id", data.get("restaurantId", "unknown")),
            status="ASSIGNED", restaurant=data["restaurant"], customer=data["customer"],
            address=data["deliveryAddress"], amount_cents=amount_cents, currency="RUB",
            courier_id=courier["id"], eta_minutes=30,
        )
        publish("delivery.courier_assigned", row)
        return row

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "delivery"}

    @app.get("/api/v1/deliveries/{delivery_id}/tracking")
    def tracking(delivery_id: str) -> dict[str, Any]:
        row = load(delivery_id)
        points = db.query_all(
            "SELECT * FROM tracking_points WHERE delivery_id = ? ORDER BY id DESC LIMIT 20",
            (delivery_id,),
        )
        courier = None
        if row["courier_id"]:
            c = db.query_one("SELECT * FROM couriers WHERE id = ?", (row["courier_id"],))
            if c:
                courier = {
                    "id": c["id"], "name": c["name"], "phone": c["phone"],
                    "rating": c["rating"], "vehicle": c["vehicle"],
                    "currentPoint": {"lat": c["lat"], "lon": c["lon"]},
                }
        result = {
            "deliveryId": row["id"],
            "status": row["status"],
            "etaMinutes": row["eta_minutes"] or 0,
        }
        if courier:
            result["courier"] = courier
        if points:
            result["lastPoint"] = {
                "lat": points[0]["lat"], "lon": points[0]["lon"], "at": points[0]["captured_at"],
            }
            result["routePreview"] = [{"lat": p["lat"], "lon": p["lon"]} for p in reversed(points)]
        return result

    @app.get("/api/v1/courier/assignments")
    def list_assignments(
        request: Request,
        status: str | None = Query(None, pattern=r"^(ASSIGNED|PICKED_UP)$"),
    ) -> list[dict[str, Any]]:
        courier_id = request.headers.get("X-Courier-Id", COURIER_DEFAULT)
        clauses = ["courier_id = ?", "status IN ('ASSIGNED', 'PICKED_UP')"]
        params: list[Any] = [courier_id]
        if status:
            clauses.append("status = ?")
            params.append(status)
        rows = db.query_all(
            f"SELECT * FROM deliveries WHERE {' AND '.join(clauses)} ORDER BY created_at", params
        )
        return [store.assignment_out(db, row) for row in rows]

    @app.post("/api/v1/courier/assignments/{delivery_id}/accept")
    def accept_assignment(delivery_id: str, request: Request) -> dict[str, Any]:
        idempotency.require_key(request)
        row = load(delivery_id)
        if row["status"] == "ASSIGNED":
            db.execute(
                "UPDATE deliveries SET accepted_at = ?, updated_at = ? WHERE id = ?",
                (now_iso(), now_iso(), delivery_id),
            )
            row = load(delivery_id)
        elif row["status"] not in {"PICKED_UP", "DELIVERED"}:
            raise ProblemException(409, "ASSIGNMENT_INVALID_STATE", "Назначение нельзя принять")
        return store.assignment_out(db, row)

    @app.post("/api/v1/courier/assignments/{delivery_id}/pickup")
    def pickup(delivery_id: str, request: Request) -> dict[str, Any]:
        idempotency.require_key(request)
        row = load(delivery_id)
        if row["status"] == "ASSIGNED":
            now = now_iso()
            db.execute(
                "UPDATE deliveries SET status = 'PICKED_UP', pickup_at = ?, updated_at = ? WHERE id = ?",
                (now, now, delivery_id),
            )
            row = load(delivery_id)
            publish("delivery.picked_up", row)
        elif row["status"] not in {"PICKED_UP", "DELIVERED"}:
            raise ProblemException(409, "ASSIGNMENT_INVALID_STATE", "Нельзя забрать заказ")
        return store.assignment_out(db, row)

    @app.post("/api/v1/courier/assignments/{delivery_id}/complete")
    def complete(delivery_id: str, request: Request, body: CompleteIn | None = None) -> dict[str, Any]:
        idempotency.require_key(request)
        row = load(delivery_id)
        if row["status"] == "PICKED_UP":
            now = now_iso()
            db.execute(
                "UPDATE deliveries SET status = 'DELIVERED', delivered_at = ?, updated_at = ? WHERE id = ?",
                (now, now, delivery_id),
            )
            if row["courier_id"]:
                db.execute("UPDATE couriers SET available = 1 WHERE id = ?", (row["courier_id"],))
            row = load(delivery_id)
            publish("delivery.completed", row)
        elif row["status"] != "DELIVERED":
            raise ProblemException(409, "ASSIGNMENT_INVALID_STATE", "Нельзя завершить доставку")
        return store.assignment_out(db, row)

    @app.post("/api/v1/courier/location", status_code=202)
    def update_location(body: LocationIn, request: Request) -> dict[str, bool]:
        courier_id = request.headers.get("X-Courier-Id", COURIER_DEFAULT)
        db.execute(
            "UPDATE couriers SET lat = ?, lon = ? WHERE id = ?",
            (body.lat, body.lon, courier_id),
        )
        active = active_courier_delivery(courier_id)
        if active:
            db.execute(
                "INSERT INTO tracking_points (delivery_id, lat, lon, captured_at) VALUES (?, ?, ?, ?)",
                (active["id"], body.lat, body.lon, body.capturedAt or now_iso()),
            )
        return {"accepted": True}

    @app.post("/internal/v1/deliveries", status_code=201)
    def create_delivery(body: CreateDeliveryIn, request: Request) -> dict[str, Any]:
        idempotency.require_key(request)
        existing = db.query_one("SELECT * FROM deliveries WHERE order_id = ?", (body.orderId,))
        if existing:
            return store.delivery_out(db, existing)
        pickup = {
            "restaurantId": body.restaurantId,
            "restaurant": body.restaurant.model_dump(),
            "customer": body.customer.model_dump(),
            "deliveryAddress": body.deliveryAddress.model_dump(),
            "amount": body.amount.model_dump(),
        }
        row = insert_from_pickup(body.orderId, pickup)
        return store.delivery_out(db, row)

    @app.get("/internal/v1/deliveries/{delivery_id}")
    def get_delivery(delivery_id: str) -> dict[str, Any]:
        return store.delivery_out(db, load(delivery_id))

    @app.post("/internal/v1/_demo/availability")
    def demo_availability(body: AvailabilityIn) -> dict[str, Any]:
        db.execute("UPDATE couriers SET available = ?", (1 if body.available else 0,))
        return {"available": body.available}

    async def on_order(event: dict[str, Any]) -> None:
        event_id = event["eventId"]
        if processed.is_processed(db, event_id, "delivery"):
            return
        payload = event["payload"]
        if event["eventType"] == "order.ready":
            existing = db.query_one("SELECT * FROM deliveries WHERE order_id = ?", (payload["orderId"],))
            if not existing:
                response = await clients.request(
                    "order", "GET", f"/internal/v1/orders/{payload['orderId']}/pickup"
                )
                if response.status_code == 200:
                    insert_from_pickup(payload["orderId"], response.json())
                else:
                    # Нет данных для доставки — фиксируем сбой, order запустит компенсацию.
                    fake = {
                        "restaurant": {"name": "unknown", "address": "unknown", "lat": 0, "lon": 0},
                        "customer": {"name": "unknown", "phone": "+70000000000"},
                        "deliveryAddress": {"city": "unknown", "street": "unknown", "house": "1", "lat": 0, "lon": 0},
                        "amount": {"value": 0, "currency": "RUB"},
                    }
                    insert_from_pickup(payload["orderId"], fake)
        elif event["eventType"] == "order.cancelled":
            row = db.query_one("SELECT * FROM deliveries WHERE order_id = ?", (payload["orderId"],))
            if row and row["status"] not in {"DELIVERED", "CANCELLED", "FAILED"}:
                db.execute(
                    "UPDATE deliveries SET status = 'CANCELLED', updated_at = ? WHERE id = ?",
                    (now_iso(), row["id"]),
                )
                if row["courier_id"]:
                    db.execute("UPDATE couriers SET available = 1 WHERE id = ?", (row["courier_id"],))
        processed.mark_processed(db, event_id, "delivery")

    bus.subscribe("orders", on_order)
    return app
