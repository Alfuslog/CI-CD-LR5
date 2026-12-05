"""Общие утилиты демо-реализации FoodFlow."""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any


def new_id() -> str:
    return str(uuid.uuid4())


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def to_cents(value: float | int | str) -> int:
    return int(round(float(value) * 100))


def from_cents(cents: int) -> float:
    return round(cents / 100, 2)


def money(cents: int, currency: str = "RUB") -> dict[str, Any]:
    return {"value": from_cents(cents), "currency": currency}


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def json_loads(value: str | None, default: Any = None) -> Any:
    if not value:
        return default
    return json.loads(value)


def request_hash(payload: Any) -> str:
    return hashlib.sha256(json_dumps(payload).encode("utf-8")).hexdigest()


def mask_recipient(value: str | None) -> str:
    if not value:
        return "demo"
    if "@" in value:
        local, _, domain = value.partition("@")
        return (local[:1] + "***@" + domain) if local else "***@" + domain
    digits = "".join(ch for ch in value if ch.isdigit())
    if len(digits) >= 4:
        return "+7***" + digits[-4:]
    return "***"


def as_uuid(value: str | None, default: str) -> str:
    if not value:
        return default
    try:
        return str(uuid.UUID(value))
    except (ValueError, AttributeError):
        return default
