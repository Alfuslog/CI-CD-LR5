from __future__ import annotations

from services.payment import store


def _payment(**over):
    row = {
        "id": "pay1", "order_id": "ord1", "status": "SUCCEEDED", "amount_cents": 134900,
        "currency": "RUB", "method": "CARD", "payment_url": "https://pay/x",
        "provider_payment_id": "pay1", "description": None, "failure_reason": None,
        "created_at": "2026-01-01T00:00:00Z", "paid_at": "2026-01-01T00:01:00Z",
        "expires_at": None,
    }
    row.update(over)
    return row


def test_payment_out_money_and_optionals():
    out = store.payment_out(_payment())
    assert out["amount"] == {"value": 1349.0, "currency": "RUB"}
    assert out["paidAt"] == "2026-01-01T00:01:00Z"
    assert "expiresAt" not in out
    assert "failureReason" not in out


def test_payment_out_failure_reason_present():
    out = store.payment_out(_payment(status="FAILED", failure_reason="PROVIDER_DECLINED"))
    assert out["status"] == "FAILED"
    assert out["failureReason"] == "PROVIDER_DECLINED"


def test_refund_out():
    row = {
        "id": "ref1", "payment_id": "pay1", "order_id": "ord1", "status": "SUCCEEDED",
        "amount_cents": 134900, "currency": "RUB", "reason": "ORDER_CANCELLED",
        "provider_refund_id": None, "created_at": "2026-01-01T00:00:00Z",
        "completed_at": "2026-01-01T00:02:00Z",
    }
    out = store.refund_out(row)
    assert out["amount"]["value"] == 1349.0
    assert out["reason"] == "ORDER_CANCELLED"
    assert "providerRefundId" not in out
