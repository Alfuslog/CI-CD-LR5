from __future__ import annotations

from services.common.util import mask_recipient
from services.notification import store


def test_mask_phone_and_email():
    assert mask_recipient("+79990001122") == "+7***1122"
    assert mask_recipient("alex@example.com") == "a***@example.com"
    assert mask_recipient(None) == "demo"


def test_notification_out():
    row = {
        "id": "n1", "channel": "PUSH", "template_code": "order_created",
        "recipient_masked": "+7***1122", "status": "SENT", "attempts": 1,
        "correlation_id": "o1", "provider_message_id": None, "error": None,
        "created_at": "2026-01-01T00:00:00Z", "sent_at": "2026-01-01T00:00:01Z",
    }
    out = store.notification_out(row)
    assert out["recipient"] == {"masked": "+7***1122"}
    assert out["status"] == "SENT"
    assert "error" not in out
