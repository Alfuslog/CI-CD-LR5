"""ASGI-приложение для uvicorn: весь демо-стенд на одном порту."""
from __future__ import annotations

from .runtime import build_runtime

runtime = build_runtime()
app = runtime.gateway
