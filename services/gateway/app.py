"""API Gateway: единственная внешняя точка входа."""
from __future__ import annotations

from typing import Any

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from ..common.errors import install_problem_handlers, problem_payload

ROUTES = {
    "restaurants": "catalog",
    "orders": "order",
    "payments": "payment",
    "deliveries": "delivery",
    "courier": "delivery",
    "notifications": "notification",
}

FORWARD_HEADERS = {
    "authorization", "content-type", "idempotency-key", "x-request-id",
    "x-customer-id", "x-customer-name", "x-courier-id", "x-provider-signature",
}


def create_gateway_app(runtime: Any) -> FastAPI:
    app = FastAPI(title="FoodFlow API Gateway", version="1.0.0")
    install_problem_handlers(app)

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "gateway": "kong-mock",
            "services": {name: "registered" for name in runtime.services},
        }

    @app.api_route(
        "/api/v1/{path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    )
    async def proxy(path: str, request: Request) -> Response:
        first = path.split("/", 1)[0]
        service = ROUTES.get(first)
        if not service:
            return JSONResponse(
                status_code=404,
                content=problem_payload(
                    404, "ROUTE_NOT_FOUND", "Маршрут не найден",
                    f"Нет сервиса для /api/v1/{path}",
                ),
                media_type="application/problem+json",
            )
        headers = {
            key: value for key, value in request.headers.items()
            if key.lower() in FORWARD_HEADERS
        }
        body = await request.body()
        try:
            response = await runtime.clients.request(
                service,
                request.method,
                f"/api/v1/{path}",
                params=request.query_params,
                content=body or None,
                headers=headers,
            )
        except httpx.HTTPError:
            return JSONResponse(
                status_code=502,
                content=problem_payload(
                    502, "BAD_GATEWAY", "Сервис недоступен",
                    f"{service}-service не ответил",
                ),
                media_type="application/problem+json",
            )

        response_headers = {
            key: value for key, value in response.headers.items()
            if key.lower() in {"content-type", "location", "retry-after"}
        }
        return Response(
            content=response.content,
            status_code=response.status_code,
            headers=response_headers,
            media_type=response.headers.get("content-type"),
        )

    return app
