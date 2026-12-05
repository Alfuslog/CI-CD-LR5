"""Единая модель ошибок Problem Details (RFC 9457)."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("foodflow.errors")


class ProblemException(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        title: str,
        detail: str | None = None,
        *,
        type_uri: str | None = None,
        errors: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(detail or title)
        self.status = status
        self.code = code
        self.title = title
        self.detail = detail
        self.type_uri = type_uri or f"https://errors.foodflow.example/{code.lower()}"
        self.errors = errors


def problem_payload(
    status: int,
    code: str,
    title: str,
    detail: str | None = None,
    *,
    type_uri: str | None = None,
    instance: str | None = None,
    trace_id: str | None = None,
    errors: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "type": type_uri or f"https://errors.foodflow.example/{code.lower()}",
        "title": title,
        "status": status,
        "code": code,
        "traceId": trace_id or "demo-trace",
    }
    if detail:
        payload["detail"] = detail
    if instance:
        payload["instance"] = instance
    if errors:
        payload["errors"] = errors
    return payload


def problem_response(
    status: int,
    code: str,
    title: str,
    detail: str | None = None,
    *,
    request: Request | None = None,
    errors: list[dict[str, str]] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content=problem_payload(
            status,
            code,
            title,
            detail,
            instance=str(request.url.path) if request else None,
            trace_id=request.headers.get("X-Request-Id") if request else None,
            errors=errors,
        ),
        media_type="application/problem+json",
    )


def install_problem_handlers(app: FastAPI) -> None:
    @app.exception_handler(ProblemException)
    async def _problem_handler(request: Request, exc: ProblemException) -> JSONResponse:
        return problem_response(
            exc.status, exc.code, exc.title, exc.detail, request=request, errors=exc.errors
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"field": ".".join(str(p) for p in err.get("loc", [])), "message": err.get("msg", "")}
            for err in exc.errors()
        ]
        return problem_response(
            422, "VALIDATION_ERROR", "Ошибка валидации", "Проверьте поля запроса",
            request=request, errors=errors,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return problem_response(
            exc.status_code,
            f"HTTP_{exc.status_code}",
            str(exc.detail) if exc.detail else "Ошибка запроса",
            request=request,
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s", request.url.path, exc_info=exc)
        return problem_response(
            500, "INTERNAL_ERROR", "Внутренняя ошибка", "Повторите запрос позже", request=request
        )
