import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine

pytestmark = pytest.mark.anyio


async def test_healthz_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/healthz")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["environment"] == "test"


async def test_readyz_checks_postgres(client: AsyncClient) -> None:
    response = await client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"postgres": "ok"}}


async def test_readyz_returns_503_when_postgres_is_unreachable(
    app: FastAPI, client: AsyncClient
) -> None:
    # Point the app at a port where nothing listens. /healthz must not care.
    real_engine = app.state.engine
    app.state.engine = create_async_engine("postgresql+asyncpg://x:x@127.0.0.1:1/x")
    try:
        ready = await client.get("/readyz")
        alive = await client.get("/healthz")
    finally:
        await app.state.engine.dispose()
        app.state.engine = real_engine

    assert ready.status_code == 503
    assert ready.json() == {"status": "not_ready", "checks": {"postgres": "error"}}
    assert alive.status_code == 200


async def test_openapi_schema_lists_health_routes(client: AsyncClient) -> None:
    response = await client.get("/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/healthz" in paths
    assert "/readyz" in paths
