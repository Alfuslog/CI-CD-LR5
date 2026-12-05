"""catalog-service: публичный каталог и внутренняя проверка меню."""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Query
from pydantic import BaseModel, Field

from ..common.errors import ProblemException, install_problem_handlers
from ..common.util import money
from . import store


class ItemIn(BaseModel):
    menuItemId: int
    quantity: int = Field(ge=1, le=20)


class ValidateIn(BaseModel):
    restaurantId: str
    items: list[ItemIn] = Field(min_length=1, max_length=50)


class StopListIn(BaseModel):
    menuItemId: int
    available: bool
    reason: str | None = "STOP_LIST"


def create_catalog_app(runtime: Any) -> FastAPI:
    app = FastAPI(title="catalog-service", version="1.1.0")
    install_problem_handlers(app)
    db = runtime.dbs["catalog"]

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "catalog"}

    @app.get("/api/v1/restaurants")
    def list_restaurants(
        city: str | None = None,
        cuisine: str | None = None,
        search: str | None = None,
        openNow: bool = False,
        page: int = Query(0, ge=0),
        size: int = Query(20, ge=1, le=100),
    ) -> dict[str, Any]:
        clauses = ["1 = 1"]
        params: list[Any] = []
        if city:
            clauses.append("city = ?")
            params.append(city)
        if cuisine:
            clauses.append("cuisines_json LIKE ?")
            params.append(f'%"{cuisine}"%')
        if openNow:
            clauses.append("open_now = 1")
        if search:
            clauses.append(
                "(name LIKE ? OR EXISTS (SELECT 1 FROM menu_items m "
                "WHERE m.restaurant_id = restaurants.id AND m.name LIKE ?))"
            )
            like = f"%{search}%"
            params.extend([like, like])
        where = " AND ".join(clauses)
        total = db.query_one(f"SELECT COUNT(*) AS c FROM restaurants WHERE {where}", params)["c"]
        rows = db.query_all(
            f"SELECT * FROM restaurants WHERE {where} ORDER BY rating DESC, name LIMIT ? OFFSET ?",
            [*params, size, page * size],
        )
        return {
            "items": [store.restaurant_out(row) for row in rows],
            "page": page,
            "size": size,
            "totalElements": total,
            "totalPages": (total + size - 1) // size,
        }

    @app.get("/api/v1/restaurants/{restaurant_id}")
    def get_restaurant(restaurant_id: str) -> dict[str, Any]:
        row = db.query_one("SELECT * FROM restaurants WHERE id = ?", (restaurant_id,))
        if not row:
            raise ProblemException(404, "RESTAURANT_NOT_FOUND", "Ресторан не найден")
        return store.restaurant_out(row)

    @app.get("/api/v1/restaurants/{restaurant_id}/menu")
    def get_menu(restaurant_id: str) -> dict[str, Any]:
        restaurant = db.query_one("SELECT * FROM restaurants WHERE id = ?", (restaurant_id,))
        if not restaurant:
            raise ProblemException(404, "RESTAURANT_NOT_FOUND", "Ресторан не найден")
        items = db.query_all(
            "SELECT * FROM menu_items WHERE restaurant_id = ? ORDER BY category, id",
            (restaurant_id,),
        )
        return store.menu_out(restaurant, items)

    @app.post("/internal/v1/menu/validate")
    def validate_menu(body: ValidateIn) -> dict[str, Any]:
        restaurant = db.query_one("SELECT * FROM restaurants WHERE id = ?", (body.restaurantId,))
        if not restaurant:
            raise ProblemException(404, "RESTAURANT_NOT_FOUND", "Ресторан не найден")
        if not restaurant["open_now"]:
            raise ProblemException(409, "RESTAURANT_CLOSED", "Ресторан не принимает заказы")
        items_out: list[dict[str, Any]] = []
        unavailable: list[dict[str, Any]] = []
        total = 0
        for requested in body.items:
            row = db.query_one(
                "SELECT * FROM menu_items WHERE id = ? AND restaurant_id = ?",
                (requested.menuItemId, body.restaurantId),
            )
            if not row:
                unavailable.append({"menuItemId": requested.menuItemId, "reason": "STOP_LIST"})
                items_out.append({
                    "menuItemId": requested.menuItemId,
                    "name": "Неизвестная позиция",
                    "unitPrice": money(0),
                    "quantity": requested.quantity,
                    "available": False,
                })
                continue
            available = bool(row["available"])
            if not available:
                unavailable.append({"menuItemId": row["id"], "reason": row["unavailable_reason"] or "STOP_LIST"})
            else:
                total += row["price_cents"] * requested.quantity
            items_out.append({
                "menuItemId": row["id"],
                "name": row["name"],
                "unitPrice": money(row["price_cents"], row["currency"]),
                "quantity": requested.quantity,
                "available": available,
            })
        return {
            "valid": not unavailable,
            "restaurantOpen": True,
            "totalAmount": money(total, "RUB"),
            "items": items_out,
            "unavailableItems": unavailable,
        }

    @app.get("/internal/v1/menu-items/{menu_item_id}")
    def get_menu_item(menu_item_id: int) -> dict[str, Any]:
        row = db.query_one("SELECT * FROM menu_items WHERE id = ?", (menu_item_id,))
        if not row:
            raise ProblemException(404, "MENU_ITEM_NOT_FOUND", "Позиция меню не найдена")
        return store.menu_item_out(row)

    @app.post("/internal/v1/_demo/stop-list")
    def demo_stop_list(body: StopListIn) -> dict[str, Any]:
        """Демо-хук: включить/выключить позицию в стоп-листе."""
        row = db.query_one("SELECT * FROM menu_items WHERE id = ?", (body.menuItemId,))
        if not row:
            raise ProblemException(404, "MENU_ITEM_NOT_FOUND", "Позиция меню не найдена")
        db.execute(
            "UPDATE menu_items SET available = ?, unavailable_reason = ? WHERE id = ?",
            (1 if body.available else 0, None if body.available else body.reason, body.menuItemId),
        )
        return {"menuItemId": body.menuItemId, "available": body.available}

    return app
