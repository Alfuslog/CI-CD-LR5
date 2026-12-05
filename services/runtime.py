"""Сборка демо-системы: 5 сервисов + in-memory брокер + Gateway."""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from .catalog import app as catalog_app, store as catalog_store
from .common.clients import ServiceClients
from .common.db import Database
from .common.events import EventBus
from .delivery import app as delivery_app, store as delivery_store
from .gateway.app import create_gateway_app
from .notification import app as notification_app, store as notification_store
from .order import app as order_app, store as order_store
from .payment import app as payment_app, store as payment_store

SERVICE_INIT = {
    "catalog": catalog_store.init_db,
    "order": order_store.init_db,
    "payment": payment_store.init_db,
    "delivery": delivery_store.init_db,
    "notification": notification_store.init_db,
}


@dataclass
class Runtime:
    data_dir: Path
    dbs: dict[str, Database] = field(default_factory=dict)
    apps: dict[str, FastAPI] = field(default_factory=dict)
    services: list[str] = field(default_factory=list)
    bus: EventBus = field(default_factory=EventBus)
    clients: ServiceClients = field(default_factory=ServiceClients)
    gateway: FastAPI | None = None
    webhook_secret: str = "demo-secret"

    async def aclose(self) -> None:
        await self.clients.aclose()
        await self.bus.aclose()


def build_runtime(data_dir: Path | str | None = None, *, reset: bool = False) -> Runtime:
    if data_dir is None:
        data_dir = Path(os.environ.get("FOODFLOW_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
    data_dir = Path(data_dir)
    if reset and data_dir.exists():
        shutil.rmtree(data_dir, ignore_errors=True)
    data_dir.mkdir(parents=True, exist_ok=True)

    runtime = Runtime(data_dir=data_dir)
    for name, init in SERVICE_INIT.items():
        db = Database(data_dir / f"{name}.db")
        init(db)
        runtime.dbs[name] = db

    runtime.services = ["catalog", "order", "payment", "delivery", "notification"]
    runtime.apps = {
        "catalog": catalog_app.create_catalog_app(runtime),
        "payment": payment_app.create_payment_app(runtime),
        "delivery": delivery_app.create_delivery_app(runtime),
        "notification": notification_app.create_notification_app(runtime),
        "order": order_app.create_order_app(runtime),
    }
    for name, service_app in runtime.apps.items():
        runtime.clients.register(name, service_app)
    runtime.gateway = create_gateway_app(runtime)
    return runtime
