from __future__ import annotations

from services.catalog import store


def _item(item_id: int, category: str, name: str, price: int, available: int = 1):
    return {
        "id": item_id, "category": category, "name": name, "description": None,
        "price_cents": price, "currency": "RUB", "weight_gram": 300,
        "available": available, "unavailable_reason": None if available else "STOP_LIST",
    }


def test_menu_out_groups_categories_and_prices():
    restaurant = {"id": "r1", "updated_at": "2026-01-01T00:00:00Z"}
    items = [
        _item(1, "Паста", "Карбонара", 59000),
        _item(2, "Паста", "Болоньезе", 54000),
        _item(3, "Десерты", "Тирамису", 32000, available=0),
    ]
    menu = store.menu_out(restaurant, items)
    assert [c["name"] for c in menu["categories"]] == ["Паста", "Десерты"]
    assert len(menu["categories"][0]["items"]) == 2
    assert menu["categories"][0]["items"][0]["price"]["value"] == 590.0
    dessert = menu["categories"][1]["items"][0]
    assert dessert["available"] is False
    assert dessert["unavailableReason"] == "STOP_LIST"


def test_restaurant_out_maps_flags_and_money():
    row = {
        "id": "r1", "name": "Паста", "description": None, "city": "Москва",
        "address": "Тверская, 12", "lat": 55.76, "lon": 37.60, "rating": 4.7,
        "review_count": 10, "cuisines_json": '["italian"]', "open_now": 1,
        "delivery_fee_cents": 14900, "min_order_cents": 50000, "eta_minutes": 35,
        "image_url": None, "updated_at": "2026-01-01T00:00:00Z",
    }
    out = store.restaurant_out(row)
    assert out["openNow"] is True
    assert out["cuisines"] == ["italian"]
    assert out["deliveryFee"] == {"value": 149.0, "currency": "RUB"}
    assert out["location"] == {"lat": 55.76, "lon": 37.60}
