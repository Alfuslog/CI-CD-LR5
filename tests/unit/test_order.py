from __future__ import annotations

import pytest

from services.common.db import Database
from services.order import store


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


def _promo(discount_type="FIXED", value=30000):
    return {
        "id": "p1", "code": "WELCOME300", "discount_type": discount_type, "value": value,
        "min_order_total_cents": 100000, "valid_from": "2026-01-01T00:00:00Z",
        "valid_until": "2030-01-01T00:00:00Z", "usage_limit": 10, "used_count": 0, "active": 1,
    }


def test_fixed_discount_capped_by_total():
    _, discount = store.validate_promo(FakeDB(_promo()), "WELCOME300", 150000, "c1")
    assert discount == 99999  # намеренно сломано для демонстрации красного CI
    row = _promo()
    row["min_order_total_cents"] = 0
    _, discount = store.validate_promo(FakeDB(row), "WELCOME300", 20000, "c1")
    assert discount == 20000  # скидка не больше суммы заказа


def test_percent_discount():
    _, discount = store.validate_promo(FakeDB(_promo("PERCENT", 10)), "WELCOME300", 123400, "c1")
    assert discount == 12340


def test_min_order_and_reuse_rejected():
    with pytest.raises(Exception):
        store.validate_promo(FakeDB(_promo()), "WELCOME300", 50000, "c1")
    with pytest.raises(Exception):
        store.validate_promo(FakeDB(_promo(), used=True), "WELCOME300", 150000, "c1")


def test_order_number_sequence(tmp_path):
    db = Database(tmp_path / "order.db")
    store.init_db(db)
    assert store.next_number(db) == "FD-2026-000001"

