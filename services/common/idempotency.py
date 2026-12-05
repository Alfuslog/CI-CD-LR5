"""Идемпотентность: таблица ключей и сохранённых ответов."""
from __future__ import annotations

import json
from typing import Any

from fastapi import Request

from .db import Database
from .errors import ProblemException
from .util import request_hash

SCHEMA = """
CREATE TABLE IF NOT EXISTS idempotency (
    key TEXT NOT NULL,
    operation TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (key, operation)
);
"""


def ensure_table(db: Database) -> None:
    db.init(SCHEMA)


def require_key(request: Request) -> str:
    key = request.headers.get("Idempotency-Key")
    if not key:
        raise ProblemException(
            400,
            "IDEMPOTENCY_KEY_REQUIRED",
            "Не передан Idempotency-Key",
            "Заголовок Idempotency-Key обязателен для этой операции",
        )
    return key


def cached(db: Database, key: str, operation: str, payload: Any) -> tuple[int, dict[str, Any]] | None:
    row = db.query_one(
        "SELECT * FROM idempotency WHERE key = ? AND operation = ?", (key, operation)
    )
    if not row:
        return None
    if row["request_hash"] != request_hash(payload):
        raise ProblemException(
            409,
            "IDEMPOTENCY_KEY_REUSED",
            "Idempotency-Key уже использован",
            "Тот же ключ передан с другим телом запроса",
        )
    return int(row["status_code"]), json.loads(row["response_json"])


def store(
    db: Database,
    key: str,
    operation: str,
    payload: Any,
    status_code: int,
    response: dict[str, Any],
    created_at: str,
) -> None:
    db.execute(
        """
        INSERT OR REPLACE INTO idempotency
            (key, operation, request_hash, status_code, response_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (key, operation, request_hash(payload), status_code,
         json.dumps(response, ensure_ascii=False), created_at),
    )
