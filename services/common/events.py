"""In-memory брокер сообщений (замена Kafka для локальной демонстрации).

Семантика: at-least-once внутри процесса, порядок сообщений сохраняется
очередью. Потребители обязаны сами обеспечивать идемпотентность по eventId.
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Any, Awaitable, Callable

from .util import new_id, now_iso

log = logging.getLogger("foodflow.events")

Handler = Callable[[dict[str, Any]], Awaitable[None]]


def envelope(
    event_type: str,
    payload: dict[str, Any],
    *,
    correlation_id: str | None = None,
    schema_version: int = 1,
) -> dict[str, Any]:
    return {
        "eventId": new_id(),
        "eventType": event_type,
        "schemaVersion": schema_version,
        "occurredAt": now_iso(),
        "correlationId": correlation_id,
        "payload": payload,
    }


class EventBus:
    def __init__(self) -> None:
        self._queue: asyncio.Queue[tuple[str, dict[str, Any]]] = asyncio.Queue()
        self._subscribers: dict[str, list[Handler]] = defaultdict(list)
        self._worker: asyncio.Task[None] | None = None
        self._pending = 0
        self._idle = asyncio.Event()
        self._idle.set()

    def subscribe(self, topic: str, handler: Handler) -> None:
        self._subscribers[topic].append(handler)

    def publish(self, topic: str, event: dict[str, Any]) -> None:
        self._ensure_started()
        self._pending += 1
        self._idle.clear()
        self._queue.put_nowait((topic, event))

    async def _run(self) -> None:
        while True:
            topic, event = await self._queue.get()
            try:
                for handler in self._subscribers.get(topic, []):
                    try:
                        await handler(event)
                    except Exception:  # noqa: BLE001 - событие не должно ронять воркер
                        log.exception("Handler failed for %s", event.get("eventType"))
            finally:
                self._queue.task_done()
                self._pending -= 1
                if self._pending == 0:
                    self._idle.set()

    def _ensure_started(self) -> None:
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._run())

    async def wait_idle(self, timeout: float = 10.0) -> None:
        """Дождаться обработки всех опубликованных событий (для тестов и демо)."""
        await asyncio.wait_for(self._idle.wait(), timeout=timeout)

    async def aclose(self) -> None:
        if self._worker and not self._worker.done():
            self._worker.cancel()
            try:
                await self._worker
            except asyncio.CancelledError:
                pass
