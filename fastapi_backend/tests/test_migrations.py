import asyncio

from alembic import command
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import alembic_config


async def _tables_and_extensions(database_url: str) -> tuple[set[str], set[str]]:
    engine = create_async_engine(database_url)
    async with engine.connect() as conn:
        tables = await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names())
        extensions = (await conn.scalars(text("SELECT extname FROM pg_extension"))).all()
    await engine.dispose()
    return set(tables), set(extensions)


def schema(database_url: str) -> tuple[set[str], set[str]]:
    # These tests are sync on purpose: Alembic's async env.py calls asyncio.run() itself,
    # which is not allowed inside a running event loop.
    return asyncio.run(_tables_and_extensions(database_url))


def test_head_has_tables_and_pgvector(database_url: str) -> None:
    tables, extensions = schema(database_url)

    assert {"tenants", "users", "alembic_version"} <= tables
    assert "vector" in extensions


def test_models_match_migrations(database_url: str) -> None:
    """`alembic check` fails if a model changed without a matching migration."""
    command.check(alembic_config(database_url))


def test_downgrade_to_base_and_back_up(database_url: str) -> None:
    """The 'stairway': every migration must undo cleanly and apply again."""
    cfg = alembic_config(database_url)

    command.downgrade(cfg, "base")
    tables, extensions = schema(database_url)
    assert tables == {"alembic_version"}
    assert "vector" not in extensions

    command.upgrade(cfg, "head")
    tables, _ = schema(database_url)
    assert {"tenants", "users"} <= tables
