from collections.abc import AsyncIterator, Iterator

import pytest
from alembic import command
from alembic.config import Config
from asgi_lifespan import LifespanManager
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from testcontainers.community.postgres import PostgresContainer

from app.core.config import Settings
from app.main import create_app

POSTGRES_IMAGE = "pgvector/pgvector:pg17"


@pytest.fixture
def anyio_backend() -> str:
    """Run async tests on asyncio only (anyio would otherwise also try trio)."""
    return "asyncio"


def alembic_config(database_url: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    cfg.attributes["configure_logger"] = False  # keep pytest's log capture intact
    return cfg


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """One throwaway Postgres for the whole test session, migrated to head."""
    with PostgresContainer(POSTGRES_IMAGE, driver="asyncpg") as postgres:
        url = postgres.get_connection_url()
        command.upgrade(alembic_config(url), "head")
        yield url


@pytest.fixture
def settings(database_url: str) -> Settings:
    # _env_file=None: ignore your local .env so tests behave the same on every machine.
    return Settings(_env_file=None, environment="test", database_url=database_url)


@pytest.fixture
async def app(settings: Settings) -> FastAPI:
    app = create_app(settings)
    # ASGITransport never sends lifespan events, so the engine would never be created.
    # LifespanManager runs startup before the test and shutdown after it.
    async with LifespanManager(app):
        yield app
        await _truncate_all_tables(app.state.engine)


async def _truncate_all_tables(engine: AsyncEngine) -> None:
    """Leave an empty database for the next test. M2 swaps this for a per-test rollback."""
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE tenants, users RESTART IDENTITY CASCADE"))


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
