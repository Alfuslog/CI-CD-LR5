"""HTTP-клиенты для синхронных вызовов между сервисами.

В демо-режиме запросы идут через ASGI-транспорт (реальный HTTP-контракт,
но без сетевого порта), поэтому весь проект запускается одной командой.
"""
from __future__ import annotations

from typing import Any

import httpx


class ServiceClients:
    def __init__(self) -> None:
        self._apps: dict[str, Any] = {}
        self._clients: dict[str, httpx.AsyncClient] = {}

    def register(self, name: str, app: Any) -> None:
        self._apps[name] = app
        self._clients.pop(name, None)

    def _client(self, name: str) -> httpx.AsyncClient:
        if name not in self._apps:
            raise RuntimeError(f"Service {name} is not registered")
        if name not in self._clients:
            self._clients[name] = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self._apps[name]),
                base_url=f"http://{name}",
                timeout=10.0,
            )
        return self._clients[name]

    async def request(self, service: str, method: str, path: str, **kwargs: Any) -> httpx.Response:
        return await self._client(service).request(method, path, **kwargs)

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.aclose()
        self._clients.clear()
