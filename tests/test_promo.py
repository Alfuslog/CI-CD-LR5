from __future__ import annotations

import pytest

from services.order.store import validate_promo


class FakeDB:
    def __init__(self, row, used=False):
        self.row = row
        self.used = used

    def query_one(self, sql, params=()):
        if "FROM promo_code" in sql:
            return self.row
        if "FROM promo_usage" in sql:
            return {"id": "usage"} if self.used else None
        return None


def test_promo_fixed_discount():
    db = FakeDB({
        "id": "p1", "code": "WELCOME300", "discount_type": "FIXED", "value": 30000,
        "min_order_total_cents": 100000, "valid_from": "2026-01-01T00:00:00Z",
        "valid_until": "2030-01-01T00:00:00Z", "usage_limit": 10, "used_count": 0, "active": 1,
    })
    promo, discount = validate_promo(db, "welcome300", 150000, "customer")
    assert promo["code"] == "WELCOME300"
    assert discount == 30000


def test_promo_percent_discount():
    db = FakeDB({
        "id": "p2", "code": "SAVE10", "discount_type": "PERCENT", "value": 10,
        "min_order_total_cents": 50000, "valid_from": "2026-01-01T00:00:00Z",
        "valid_until": "2030-01-01T00:00:00Z", "usage_limit": 10, "used_count": 0, "active": 1,
    })
    _, discount = validate_promo(db, "SAVE10", 123400, "customer")
    assert discount == 12340


def test_promo_min_order_and_reuse():
    row = {
        "id": "p1", "code": "WELCOME300", "discount_type": "FIXED", "value": 30000,
        "min_order_total_cents": 100000, "valid_from": "2026-01-01T00:00:00Z",
        "valid_until": "2030-01-01T00:00:00Z", "usage_limit": 10, "used_count": 0, "active": 1,
    }
    with pytest.raises(Exception) as error:
        validate_promo(FakeDB(row), "WELCOME300", 50000, "customer")
    assert "минимальной" in str(error.value)

    with pytest.raises(Exception) as error:
        validate_promo(FakeDB(row, used=True), "WELCOME300", 150000, "customer")
    assert "уже использован" in str(error.value)
