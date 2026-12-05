"""notification-service: журнал отправок и обработка событий."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Query, Request
from pydantic import BaseModel, Field

from ..common import idempotency, processed
from ..common.errors import ProblemException, install_problem_handlers
from ..common.util import mask_recipient, new_id, now_iso
from . import store

log = logging.getLogger("foodflow.notification")


class RecipientIn(BaseModel):
    userId: str | None = None
    phone: str | None = None
    email: str | None = None
    deviceToken: str | None = None


class SendIn(BaseModel):
    recipient: RecipientIn
    channel: str = Field(pattern=r"^(EMAIL|SMS|PUSH)$")
    templateCode: str = Field(max_length=64)
    variables: dict[str, str] = Field(default_factory=dict)
    correlationId: str | None = None


def create_notification_app(runtime: Any) -> FastAPI:
    app = FastAPI(title="notification-service", version="1.1.0")
    install_problem_handlers(app)
    db = runtime.dbs["notification"]
    processed.ensure_table(db)
    idempotency.ensure_table(db)

    def insert(
        *, channel: str, template: str, recipient: str, correlation_id: str | None,
        status: str = "SENT", error: str | None = None,
    ) -> dict[str, Any]:
        notification_id = new_id()
        now = now_iso()
        db.execute(
            "INSERT INTO notifications (id, channel, template_code, recipient_masked, status, "
            "attempts, correlation_id, provider_message_id, error, created_at, sent_at) "
            "VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)",
            (
                notification_id, channel, template, recipient, status, correlation_id,
                "demo-" + notification_id[:8], error, now, now if status == "SENT" else None,
            ),
        )
        log.info("notification %s %s -> %s", channel, template, recipient)
        return store.notification_out(
            db.query_one("SELECT * FROM notifications WHERE id = ?", (notification_id,))
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "notification"}

    @app.get("/api/v1/notifications")
    def list_notifications(
        channel: str | None = None,
        status: str | None = None,
        recipient: str | None = None,
        page: int = Query(0, ge=0),
        size: int = Query(20, ge=1, le=100),
    ) -> dict[str, Any]:
        clauses = ["1 = 1"]
        params: list[Any] = []
        if channel:
            clauses.append("channel = ?")
            params.append(channel)
        if status:
            clauses.append("status = ?")
            params.append(status)
        if recipient:
            clauses.append("recipient_masked LIKE ?")
            params.append(f"%{recipient}%")
        where = " AND ".join(clauses)
        total = db.query_one(f"SELECT COUNT(*) AS c FROM notifications WHERE {where}", params)["c"]
        rows = db.query_all(
            f"SELECT * FROM notifications WHERE {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
            [*params, size, page * size],
        )
        return {
            "items": [store.notification_out(row) for row in rows],
            "page": page, "size": size, "totalElements": total,
            "totalPages": (total + size - 1) // size,
        }

    @app.get("/api/v1/notifications/{notification_id}")
    def get_notification(notification_id: str) -> dict[str, Any]:
        row = db.query_one("SELECT * FROM notifications WHERE id = ?", (notification_id,))
        if not row:
            raise ProblemException(404, "NOTIFICATION_NOT_FOUND", "Уведомление не найдено")
        return store.notification_out(row)

    @app.post("/internal/v1/notifications", status_code=202)
    def send_notification(body: SendIn, request: Request) -> dict[str, Any]:
        idempotency.require_key(request)
        key = request.headers["Idempotency-Key"]
        payload = body.model_dump()
        cached = idempotency.cached(db, key, "send_notification", payload)
        if cached:
            return cached[1]
        recipient_value = body.recipient.phone or body.recipient.email or body.recipient.userId
        result = insert(
            channel=body.channel,
            template=body.templateCode,
            recipient=mask_recipient(recipient_value),
            correlation_id=body.correlationId,
        )
        idempotency.store(db, key, "send_notification", payload, 202, result, now_iso())
        return result

    async def on_event(event: dict[str, Any]) -> None:
        event_id = event["eventId"]
        if processed.is_processed(db, event_id, "notification"):
            return
        payload = event["payload"]
        template = event["eventType"].replace(".", "_")
        if not db.query_one("SELECT 1 FROM templates WHERE code = ?", (template,)):
            template = "order_created"
        insert(
            channel="PUSH",
            template=template,
            recipient=mask_recipient(payload.get("customerPhone") or "+79990001122"),
            correlation_id=payload.get("orderId") or event.get("correlationId"),
        )
        processed.mark_processed(db, event_id, "notification")

    for topic in ("orders", "payments", "deliveries"):
        runtime.bus.subscribe(topic, on_event)

    return app
