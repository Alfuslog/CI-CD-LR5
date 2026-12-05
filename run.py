"""Локальный запуск демо-стенда: http://localhost:8080."""
from __future__ import annotations

import uvicorn

if __name__ == "__main__":
    uvicorn.run("services.host:app", host="127.0.0.1", port=8080)
