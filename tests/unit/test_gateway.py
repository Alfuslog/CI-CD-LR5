from __future__ import annotations

from services.gateway.app import ROUTES


def test_public_routes_map_to_services():
    assert ROUTES["restaurants"] == "catalog"
    assert ROUTES["orders"] == "order"
    assert ROUTES["payments"] == "payment"
    assert ROUTES["deliveries"] == "delivery"
    assert ROUTES["courier"] == "delivery"
    assert ROUTES["notifications"] == "notification"


def test_internal_paths_are_not_routed():
    assert "internal" not in ROUTES
    assert all(not key.startswith("internal") for key in ROUTES)
