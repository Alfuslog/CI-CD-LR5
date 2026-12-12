from __future__ import annotations

from services.common.db import Database
from services.delivery import store


def _db(tmp_path):
    db = Database(tmp_path / "delivery.db")
    store.init_db(db)
    return db


def test_couriers_seeded_and_available(tmp_path):
    db = _db(tmp_path)
    couriers = db.query_all("SELECT * FROM couriers WHERE available = 1")
    assert len(couriers) == 2


def test_create_delivery_and_assignment_out(tmp_path):
    db = _db(tmp_path)
    row = store.create_delivery_row(
        db, delivery_id="d1", order_id="o1", restaurant_id="r1", status="ASSIGNED",
        restaurant={"name": "Паста", "address": "Тверская", "lat": 55.7, "lon": 37.6},
        customer={"name": "Иван", "phone": "+79990001122"},
        address={"city": "Москва", "street": "Тверская", "house": "12", "lat": 55.75, "lon": 37.61},
        amount_cents=134900, currency="RUB", courier_id=store.COURIER_1, eta_minutes=30,
    )
    out = store.assignment_out(db, row)
    assert out["deliveryId"] == "d1"
    assert out["courierId"] == store.COURIER_1
    assert out["amount"]["value"] == 1349.0
    assert out["customerPhone"] == "+79990001122"


def test_no_available_courier_after_booking(tmp_path):
    db = _db(tmp_path)
    db.execute("UPDATE couriers SET available = 0")
    assert db.query_one("SELECT * FROM couriers WHERE available = 1") is None
