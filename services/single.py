"""Запуск API одного сервиса отдельным процессом/контейнером.

Используется per-service Docker-образами в CI (ЛР5). Образ содержит общий код
демо-стенда, но наружу публикует только API указанного сервиса.
"""
from __future__ import annotations

import os

import uvicorn

from .runtime import build_runtime

SERVICE = os.environ.get("FOODFLOW_SERVICE", "gateway")

runtime = build_runtime()
app = runtime.gateway if SERVICE == "gateway" else runtime.apps[SERVICE]

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
