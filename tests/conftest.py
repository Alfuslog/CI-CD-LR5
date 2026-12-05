from __future__ import annotations

import pytest_asyncio
import httpx

from services.runtime import build_runtime


@pytest_asyncio.fixture
async def runtime(tmp_path):
    rt = build_runtime(tmp_path / "data", reset=True)
    yield rt
    await rt.aclose()


@pytest_asyncio.fixture
async def client(runtime):
    transport = httpx.ASGITransport(app=runtime.gateway)
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway") as c:
        yield c
