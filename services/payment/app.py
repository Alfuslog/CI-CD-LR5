"""payment-service: платежи, возвраты и webhook провайдера."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import FastAPI, Request
from pydantic import BaseModel, Field

from ..common import idempotency
from ..common.errors import ProblemException, install_problem_handlers
from ..common.events import envelope
from ..common.models import MoneyIn
from ..common.util import new_id, now_iso, to_cents
from . import store


class CreatePaymentIn(BaseModel):
    orderId: str
    amount: MoneyIn
    method: str = Field(pattern=r"^(CARD|SBP)$")
    description: str | None = Field(default=None, max_length=128)
    returnUrl: str | None = None


class RefundIn(BaseModel):
    amount: MoneyIn | None = None
    reason: str = Field(pattern=r"^(ORDER_CANCELLED|RESTAURANT_REJECTED|DELIVERY_FAILED|DUPLICATE_PAYMENT)$")


class WebhookPayment(BaseModel):
    providerPaymentId: str
    status: str | None = None
    amount: MoneyIn | None = None
    capturedAt: str | None = None


class WebhookIn(BaseModel):
    providerEventId: str
    event: str = Field(pattern=r"^(payment\.succeeded|payment\.canceled|refund\.succeeded)$")
    payment: WebhookPayment


def create_payment_app(runtime: Any) -> FastAPI:
    app = FastAPI(title="payment-service", version="1.1.0")
    install_problem_handlers(app)
    db = runtime.dbs["payment"]
    bus = runtime.bus
    idempotency.ensure_table(db)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "payment"}

    @app.post("/internal/v1/payments", status_code=201)
    def create_payment(body: CreatePaymentIn, request: Request) -> dict[str, Any]:
        key = idempotency.require_key(request)
        payload = body.model_dump()
        cached = idempotency.cached(db, key, "create_payment", payload)
        if cached:
            return cached[1]

        existing = db.query_one("SELECT * FROM payments WHERE order_id = ?", (body.orderId,))
        if existing:
            return store.payment_out(existing)

        payment_id = new_id()
        now = datetime.now(timezone.utc)
        created = now.replace(microsecond=0).isoformat().replace("+00:00", "Z")
        expires = (now + timedelta(minutes=15)).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        db.execute(
            "INSERT INTO payments (id, order_id, status, amount_cents, currency, method, "
            "payment_url, provider_payment_id, description, created_at, expires_at) "
            "VALUES (?, ?, 'PENDING', ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                payment_id, body.orderId, to_cents(body.amount.value), body.amount.currency,
                body.method, f"https://pay.foodflow.local/{payment_id}", payment_id,
                body.description, created, expires,
            ),
        )
        result = store.payment_out(db.query_one("SELECT * FROM payments WHERE id = ?", (payment_id,)))
        idempotency.store(db, key, "create_payment", payload, 201, result, created)
        return result

    @app.get("/internal/v1/payments/{payment_id}")
    def get_payment_internal(payment_id: str) -> dict[str, Any]:
        row = db.query_one("SELECT * FROM payments WHERE id = ?", (payment_id,))
        if not row:
            raise ProblemException(404, "PAYMENT_NOT_FOUND", "Платёж не найден")
        return store.payment_out(row)

    @app.get("/api/v1/payments/{payment_id}")
    def get_payment(payment_id: str) -> dict[str, Any]:
        row = db.query_one("SELECT * FROM payments WHERE id = ?", (payment_id,))
        if not row:
            raise ProblemException(404, "PAYMENT_NOT_FOUND", "Платёж не найден")
        return store.payment_out(row)

    @app.post("/internal/v1/payments/{payment_id}/refunds", status_code=201)
    def create_refund(payment_id: str, body: RefundIn, request: Request) -> dict[str, Any]:
        key = idempotency.require_key(request)
        payload = {"paymentId": payment_id, **body.model_dump()}
        cached = idempotency.cached(db, key, "create_refund", payload)
        if cached:
            return cached[1]

        payment = db.query_one("SELECT * FROM payments WHERE id = ?", (payment_id,))
        if not payment:
            raise ProblemException(404, "PAYMENT_NOT_FOUND", "Платёж не найден")
        if payment["status"] in {"REFUNDED", "CANCELLED", "FAILED", "PENDING", "CREATED"}:
            raise ProblemException(
                409, "PAYMENT_NOT_REFUNDABLE", "Возврат невозможен",
                f"Платёж находится в статусе {payment['status']}",
            )
        existing = db.query_one("SELECT * FROM refunds WHERE order_id = ?", (payment["order_id"],))
        if existing:
            return store.refund_out(existing)

        amount_cents = (
            to_cents(body.amount.value) if body.amount else payment["amount_cents"]
        )
        if amount_cents <= 0 or amount_cents > payment["amount_cents"]:
            raise ProblemException(400, "REFUND_AMOUNT_INVALID", "Некорректная сумма возврата")

        refund_id = new_id()
        now = now_iso()
        db.execute(
            "INSERT INTO refunds (id, payment_id, order_id, status, amount_cents, currency, "
            "reason, provider_refund_id, created_at, completed_at) "
            "VALUES (?, ?, ?, 'SUCCEEDED', ?, ?, ?, ?, ?, ?)",
            (
                refund_id, payment_id, payment["order_id"], amount_cents,
                payment["currency"], body.reason, new_id(), now, now,
            ),
        )
        new_status = "REFUNDED" if amount_cents == payment["amount_cents"] else "PARTIALLY_REFUNDED"
        db.execute("UPDATE payments SET status = ? WHERE id = ?", (new_status, payment_id))
        result = store.refund_out(db.query_one("SELECT * FROM refunds WHERE id = ?", (refund_id,)))
        idempotency.store(db, key, "create_refund", payload, 201, result, now)

        bus.publish("payments", envelope(
            "payment.refunded",
            {
                "paymentId": payment_id,
                "orderId": payment["order_id"],
                "amount": round(amount_cents / 100, 2),
                "currency": payment["currency"],
                "refundId": refund_id,
                "reason": body.reason,
            },
            correlation_id=payment["order_id"],
        ))
        return result

    @app.post("/api/v1/payments/provider/webhook")
    def provider_webhook(body: WebhookIn, request: Request) -> dict[str, bool]:
        signature = request.headers.get("X-Provider-Signature")
        if signature != runtime.webhook_secret:
            raise ProblemException(401, "WEBHOOK_SIGNATURE_INVALID", "Неверная подпись webhook")
        if db.query_one("SELECT 1 FROM provider_events WHERE id = ?", (body.providerEventId,)):
            return {"received": True}
        payment = db.query_one(
            "SELECT * FROM payments WHERE provider_payment_id = ?",
            (body.payment.providerPaymentId,),
        )
        if not payment:
            raise ProblemException(404, "PAYMENT_NOT_FOUND", "Платёж не найден")
        db.execute(
            "INSERT INTO provider_events (id, received_at) VALUES (?, ?)",
            (body.providerEventId, now_iso()),
        )

        if body.event == "payment.succeeded":
            db.execute(
                "UPDATE payments SET status = 'SUCCEEDED', paid_at = ? WHERE id = ?",
                (body.payment.capturedAt or now_iso(), payment["id"]),
            )
            bus.publish("payments", envelope(
                "payment.completed",
                {
                    "paymentId": payment["id"],
                    "orderId": payment["order_id"],
                    "amount": round(payment["amount_cents"] / 100, 2),
                    "currency": payment["currency"],
                    "method": payment["method"],
                },
                correlation_id=payment["order_id"],
            ))
        elif body.event == "payment.canceled":
            db.execute(
                "UPDATE payments SET status = 'FAILED', failure_reason = 'PROVIDER_DECLINED' WHERE id = ?",
                (payment["id"],),
            )
            bus.publish("payments", envelope(
                "payment.failed",
                {
                    "paymentId": payment["id"],
                    "orderId": payment["order_id"],
                    "amount": round(payment["amount_cents"] / 100, 2),
                    "currency": payment["currency"],
                    "method": payment["method"],
                    "reason": "PROVIDER_DECLINED",
                },
                correlation_id=payment["order_id"],
            ))
        return {"received": True}

    return app
