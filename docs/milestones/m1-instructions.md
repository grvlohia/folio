# M1 · Data layer: step-by-step

> **Goal:** Postgres with pgvector in Docker, async SQLAlchemy behind repositories, and the schema under Alembic.
>
> **Time:** about 1.5 weeks at 8–10 h (12–15 h). Parts A–C take about 5 h, Parts D–E about 4 h, the async lab (Part F) about 2 h, and Part G about 2 h.
>
> **Done when:**
>
> 1. `alembic upgrade head` builds an empty database and `alembic downgrade base` cleans it.
> 2. You can explain the lab's three numbers: blocked loop, non-blocking await, threadpool of 40.
> 3. (From the plan's ground rules) the test suite covers the new code and CI is green.

Every command and code block in this guide was run end to end on Dec 8, 2026, on top of the finished M0 repo, with Python 3.13, FastAPI 0.165, SQLAlchemy 2.1, Alembic 1.20, asyncpg 0.32, testcontainers 4.15 and Docker Desktop 28. If a newer version prints something slightly different, the steps still apply.

---

## Table of contents

- [What M1 adds, and where it differs from the plan](#what-m1-adds-and-where-it-differs-from-the-plan)
- [What you will have at the end](#what-you-will-have-at-the-end)
- [Part A — Branch and local infrastructure](#part-a--branch-and-local-infrastructure) (steps 1–3)
- [Part B — Engine, sessions and readiness](#part-b--engine-sessions-and-readiness) (steps 4–9)
- [Part C — Models and the first migration](#part-c--models-and-the-first-migration) (steps 10–17)
- [Part D — DTOs, repositories, services, routers](#part-d--dtos-repositories-services-routers) (steps 18–20)
- [Part E — Tests against a real Postgres](#part-e--tests-against-a-real-postgres) (steps 21–24)
- [Part F — The async physics lab](#part-f--the-async-physics-lab) (steps 25–27)
- [Part G — Contract, CI, ADRs, PR, tag](#part-g--contract-ci-adrs-pr-tag) (steps 28–32)
- [Final checklist](#final-checklist)
- [Troubleshooting](#troubleshooting)
- [Concepts you met in M1](#concepts-you-met-in-m1)

---

## What M1 adds, and where it differs from the plan

M1 gives Folio a database. By the end, a request flows through four layers, and each layer has one job:

```text
 HTTP request
     │
     ▼
 router.py      parse input, call a service, map domain errors → status codes, return a DTO
     │
     ▼
 service.py     business rules ("the tenant must exist", "hash the password"); never imports FastAPI
     │
     ▼
 repository.py  the only code that builds queries; talks to an AsyncSession
     │
     ▼
 AsyncSession ──▶ connection pool (AsyncEngine, created in the lifespan) ──▶ Postgres 17 + pgvector
```

A few choices differ from a literal reading of the plan. Each one is small and explained where it happens.

| Plan says | This guide does | Why |
| --- | --- | --- |
| SQLAlchemy 2.0 | SQLAlchemy **2.1** | the current release; the 2.0-style API you learn is identical. 2.1 no longer installs `greenlet` by default, so you install `sqlalchemy[asyncio]` |
| `modules/auth/` holds the user model | a separate `modules/users/` | M2's `auth` module will *use* users (tokens, login), but users exist without auth |
| password hashing in M2 | `pwdlib[argon2]` arrives now, for hashing only | the `users` table has a `hashed_password` column; storing plain text even for a week is a habit worth never forming. M2 adds verification and JWTs |
| testcontainers and `LifespanManager` in M2 | both arrive now | M1 is where the lifespan first creates something tests need (the engine). M2 adds the per-test transaction rollback on top |
| `/readyz` checks Postgres in M9 | `/readyz` checks Postgres now | M0 promised it, and the check is three lines once an engine exists. M5 adds Redis, M9 tunes the timeouts |
| no HTTP routes for tenants and users in M1 | temporary, **unauthenticated** `POST /tenants`, `POST /tenants/{id}/users`, `GET …` routes | you need a way to drive the layers end to end. M2 replaces user creation with `/auth/register`; M3 locks the rest behind auth and roles |

What M1 does **not** do: no auth (M2), no tenant isolation rules (M3), no Redis client (M5), no vector columns yet (M5). The `vector` extension is enabled now because the brief asks the first migration to do it.

---

## What you will have at the end

New and changed files only (`★` new, `✎` changed):

```text
folio/
├── docker-compose.yml                         ★ postgres (pgvector) + redis
├── Makefile                                   ✎ up, down, db-reset, psql, migrate, migration, downgrade, lab
├── docs/
│   ├── adr/
│   │   ├── 0003-store-enums-as-varchar-with-check.md   ★
│   │   └── 0004-test-against-real-postgres-with-testcontainers.md  ★
│   └── milestones/
│       ├── m1-instructions.md                 ★ this file
│       └── m1-async-lab.md                    ★ your lab numbers and explanation
├── fastapi_backend/
│   ├── alembic.ini                            ★
│   ├── alembic/
│   │   ├── env.py                             ★ async; URL from Settings
│   │   ├── script.py.mako
│   │   └── versions/
│   │       └── 2026_12_..._create_tenants_and_users.py  ★
│   ├── app/
│   │   ├── main.py                            ✎ lifespan creates/disposes the engine; lab router
│   │   ├── models.py                          ★ imports every model for Alembic
│   │   ├── core/
│   │   │   ├── config.py                      ✎ database_*, enable_lab
│   │   │   ├── db.py                          ★ Base, mixins, engine, sessionmaker
│   │   │   ├── errors.py                      ★ NotFoundError, ConflictError
│   │   │   └── security.py                    ★ hash_password (pwdlib, Argon2)
│   │   ├── api/
│   │   │   ├── deps.py                        ✎ EngineDep, SessionDep
│   │   │   ├── health.py                      ✎ real /readyz
│   │   │   ├── lab.py                         ★ the async physics lab
│   │   │   └── router.py                      ✎ includes tenants and users
│   │   └── modules/
│   │       ├── tenants/                       ★ models, schemas, repository, service, router
│   │       └── users/                         ★ models, schemas, repository, service, router
│   ├── tests/
│   │   ├── conftest.py                        ✎ Postgres testcontainer + LifespanManager
│   │   ├── test_health.py                     ✎ readiness against a real DB
│   │   ├── test_lab.py                        ★
│   │   ├── test_migrations.py                 ★ head, alembic check, downgrade/upgrade
│   │   ├── test_tenants.py                    ★
│   │   └── test_users.py                      ★
│   ├── .env.example                           ✎
│   ├── pyproject.toml                         ✎ new deps, ruff known-third-party
│   └── uv.lock                                ✎
└── nextjs-frontend/
    ├── openapi.json                           ✎ regenerated (new routes)
    └── lib/api/schema.d.ts                    ✎ regenerated
```

---

## Part A — Branch and local infrastructure

### Step 1 — Start the `m1` branch

```bash
cd ~/Development/opensource-projects/folio
git switch main && git pull
git switch -c m1
```

Make sure Docker Desktop (or Colima, OrbStack…) is running:

```bash
docker info --format '{{.ServerVersion}}'   # prints a version, not "Cannot connect"
docker compose version                       # v2.x
```

### Step 2 — `docker-compose.yml` at the repo root

The plan wants Postgres with pgvector and Redis in compose. For now the API and web apps still run on your machine (`make dev`); M9 puts them in containers too.

```yaml
# Local infrastructure for Folio. The API and web apps still run on your machine
# (make dev) until M9 puts them in containers too.
name: folio

services:
  postgres:
    image: pgvector/pgvector:pg17
    environment:
      POSTGRES_USER: folio
      POSTGRES_PASSWORD: folio
      POSTGRES_DB: folio
    ports:
      - "5432:5432"
    volumes:
      - postgres-data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U folio -d folio"]
      interval: 2s
      timeout: 3s
      retries: 15

  redis:
    image: redis:8-alpine
    ports:
      - "6379:6379"
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 2s
      timeout: 3s
      retries: 15

volumes:
  postgres-data:
```

What each part does:

- `**name: folio**` fixes the compose project name, so containers are called `folio-postgres-1` and the volume `folio_postgres-data`, no matter which folder you run from.
- `**pgvector/pgvector:pg17**` is the official Postgres 17 image with the pgvector extension *installed*. Installed is not enabled: your first migration runs `CREATE EXTENSION vector` (step 16).
- `**ports: "5432:5432"**` publishes Postgres on `localhost:5432` so the API (running on your Mac) can reach it. If you already run a Postgres locally, see [Troubleshooting](#troubleshooting).
- **The named volume** `postgres-data` keeps your data across `docker compose down`. `down -v` deletes it.
- `**healthcheck**`: `pg_isready` answers "accepting connections". `docker compose up --wait` blocks until every service is healthy, so the next command never races a starting database.
- **Redis** is here because the plan says so, but nothing uses it until M5. It costs a few MB of RAM.

> The credentials `folio`/`folio` are for a database bound to your laptop. Real secrets arrive in M10 through Secrets Manager. Never reuse this pattern for anything reachable from the internet.

Start it:

```bash
docker compose up -d --wait
docker compose ps
# NAME               ... STATUS
# folio-postgres-1   ... Up 3 seconds (healthy)
# folio-redis-1      ... Up 3 seconds (healthy)

docker compose exec postgres psql -U folio -d folio \
  -c "select version();" \
  -c "select name, default_version from pg_available_extensions where name = 'vector';"
# PostgreSQL 17.x ...
#   name  | default_version
#  vector | 0.8.x
```

`pg_available_extensions` shows `vector` is available; `\dx` (installed extensions) would not list it yet.

### Step 3 — Makefile: infrastructure targets

Add this block to the root `Makefile`, above `# ---------- dev servers ----------`. Recipes must be indented with a **TAB**.

```make
# ---------- local infrastructure (docker compose) ----------
.PHONY: up down db-reset psql
up: ## Start Postgres (pgvector) and Redis and wait until they are healthy
	docker compose up -d --wait

down: ## Stop the containers (the database volume is kept)
	docker compose down

db-reset: ## Delete the database volume, start fresh and run every migration
	docker compose down -v
	docker compose up -d --wait
	$(MAKE) migrate

psql: ## Open psql inside the Postgres container
	docker compose exec postgres psql -U folio -d folio
```

`db-reset` calls `migrate`, which you add in step 17. `make help` lists the new targets.

---

## Part B — Engine, sessions and readiness

All commands from here on run in `fastapi_backend/` unless stated otherwise.

### Step 4 — Add dependencies

```bash
cd fastapi_backend
uv add "sqlalchemy[asyncio]" asyncpg alembic "pwdlib[argon2]"
uv add --dev "testcontainers[postgres]" asgi-lifespan
```

| Package | Node equivalent | Role |
| --- | --- | --- |
| `sqlalchemy[asyncio]` | Prisma / Drizzle (ORM + query builder) | models, queries, sessions. The `[asyncio]` extra installs `greenlet`, which SQLAlchemy's async layer needs |
| `asyncpg` | `pg` / `postgres.js` | the async Postgres driver. SQLAlchemy talks to it; you never import it |
| `alembic` | `prisma migrate` / `drizzle-kit` | versioned schema migrations, written in Python |
| `pwdlib[argon2]` | `argon2` / `bcrypt` | password hashing; what the FastAPI security tutorial uses |
| `testcontainers[postgres]` | `testcontainers` (same library, JS port) | starts a throwaway Postgres container from pytest |
| `asgi-lifespan` | — | runs your app's lifespan inside tests (step 21) |

Check the result:

```bash
uv run python -c "import sqlalchemy, alembic, asyncpg; print(sqlalchemy.__version__, alembic.__version__, asyncpg.__version__)"
# 2.1.x 1.20.x 0.32.x
```

Then tell ruff that `alembic` is a third-party package. Without this, once you create the `alembic/` folder in step 14, ruff's import sorter sees a local folder called `alembic` and decides the package is *yours*, so it sorts `from alembic import ...` into the wrong block and flags `I001`. In `pyproject.toml`:

```toml
[tool.ruff.lint.isort]
known-first-party = ["app", "commands"]
# The local alembic/ folder would otherwise make ruff treat the alembic package as ours.
known-third-party = ["alembic"]
```

### Step 5 — Settings: database fields

Add the database and lab settings to `app/core/config.py`. The whole file:

```python
"""Application settings, read from environment variables and an optional .env file."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Folio API"
    app_version: str = "0.1.0"
    environment: Literal["local", "test", "dev", "prod"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Origins allowed to call the API from a browser. Read from env as JSON:
    # CORS_ORIGINS='["http://localhost:3000"]'
    cors_origins: list[str] = ["http://localhost:3000"]

    # Set to an empty string to hide /docs, /redoc and /openapi.json.
    openapi_url: str = "/openapi.json"

    # --- Database (M1) ---
    # SecretStr hides the password in repr() and logs; call .get_secret_value() to use it.
    database_url: SecretStr = SecretStr("postgresql+asyncpg://folio:folio@localhost:5432/folio")
    database_echo: bool = False  # log every SQL statement
    database_pool_size: int = 5
    database_max_overflow: int = 10

    # --- Async physics lab (M1) ---
    enable_lab: bool = False


@lru_cache
def get_settings() -> Settings:
    """Build Settings once per process; every later call returns the cached object."""
    return Settings()
```

- `**postgresql+asyncpg://**`: the part after `+` picks the driver. In M5 the Celery worker will use `postgresql+psycopg://` with the same host and database.
- `**SecretStr**`: `print(get_settings())` now shows `database_url=SecretStr('**********')`. Anything that logs settings, a traceback included, no longer leaks the password. The cost is calling `.get_secret_value()` where you need the string.
- **The default points at the compose database**, so `make dev` works with no `.env` changes. In M10 the real URL comes from the environment.
- `**database_echo**`: set `DATABASE_ECHO=true` in `.env` to see every SQL statement in the API logs. Use it while learning; it is noisy.
- `**enable_lab**`: off by default. Part F turns it on.

Add the new keys to `fastapi_backend/.env.example`:

```dotenv
# Copy to .env and adjust. Every key is optional: Settings has defaults.
APP_NAME="Folio API"
ENVIRONMENT=local
LOG_LEVEL=INFO
CORS_ORIGINS=["http://localhost:3000"]
OPENAPI_URL=/openapi.json

# Database (M1). Matches docker-compose.yml.
DATABASE_URL=postgresql+asyncpg://folio:folio@localhost:5432/folio
DATABASE_ECHO=false

# Async physics lab (M1). Only honoured when ENVIRONMENT=local.
ENABLE_LAB=false
```

Copy the new lines into your own `.env` as well.

**Checkpoint:**

```bash
uv run python -c "from app.core.config import get_settings; print(get_settings().database_url)"
# **********
```

### Step 6 — The engine, the session factory and the model base: `app/core/db.py`

```python
"""Database engine, session factory and the declarative Base for every model."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.config import Settings

# Predictable constraint names, so Alembic can drop and rename them in later migrations.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class UUIDPrimaryKeyMixin:
    # sort_order puts `id` first and the timestamps last in CREATE TABLE.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4, sort_order=-10)


class TimestampMixin:
    # Fetch server-generated values (created_at, updated_at) with RETURNING on INSERT *and*
    # UPDATE. Otherwise SQLAlchemy expires them after an UPDATE, and reading one would need
    # a lazy load, which async sessions forbid (MissingGreenlet).
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), sort_order=10
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), sort_order=10
    )


def create_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.database_url.get_secret_value(),
        echo=settings.database_echo,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_pre_ping=True,
    )


def create_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
```

This file packs most of M1's SQLAlchemy ideas. Take them one at a time.

**Engine vs session.** These are the two objects you will use constantly.

| Object | Lifetime | What it is | Node analogy |
| --- | --- | --- | --- |
| `AsyncEngine` | one per process, created in the lifespan | a connection **pool** plus dialect knowledge | `new Pool()` from `pg` |
| `AsyncSession` | one per request | a **unit of work**: tracks the objects you load and change, and turns them into one transaction | a Prisma interactive transaction, roughly |

**Pool settings.** `pool_size=5` connections stay open; `max_overflow=10` more may open under load and close afterwards, so at most 15 per API process. That matters later: RDS has a connection limit, and every ECS task has its own pool. `pool_pre_ping=True` runs a cheap check before handing out a pooled connection, so a connection Postgres closed (a restart, an idle timeout) is replaced instead of failing your request.

`expire_on_commit=False`**.** By default, after `commit()` SQLAlchemy marks every loaded attribute as stale, so the next access reloads it from the database. In sync code that reload is invisible. In async code it is an implicit I/O call that cannot be awaited, so it fails with `MissingGreenlet`. Turning it off means objects keep their values after commit. You still convert to DTOs before the session closes, so nothing goes stale in practice.

`eager_defaults`**.** Some values are produced by Postgres, not Python: `created_at` (`server_default=func.now()`) and `updated_at` (`onupdate=func.now()`). After an INSERT, SQLAlchemy 2.x already fetches server defaults with `RETURNING`. After an UPDATE it does not: it marks `updated_at` as expired, and the next read would be a lazy load, which is `MissingGreenlet` again. I hit exactly this while testing this guide. `eager_defaults=True` adds those columns to the `RETURNING` of UPDATEs too. M1 never updates a row, but M3's tier switch will, and this saves you that debugging session. The `noqa: RUF012` silences ruff's "mutable class attribute" warning; SQLAlchemy reads this dict, nothing mutates it.

`default=uuid.uuid4` **runs at flush, not at construction.** `Tenant(name="Acme").id` is `None` until the INSERT is sent. You'll see why that matters in step 18.

**Why UUID primary keys.** Integer ids are guessable and leak counts ("tenant 42 means 41 others exist"). M3's cross-tenant test also relies on ids that can't be enumerated. Python 3.14 adds `uuid.uuid7()` (time-ordered, friendlier to B-tree indexes); on 3.13, `uuid4` is fine at Folio's size.

`timezone=True`**.** Maps to Postgres `timestamptz`. Store instants in UTC and let the frontend format them for the user. Naive timestamps are a classic source of off-by-hours bugs.

**The naming convention.** Without it, Postgres invents constraint names like `users_email_key`, and a later migration that drops the constraint must guess the name. With it, every name is predictable: `uq_users_email`, `fk_users_tenant_id_tenants`, `ck_users_role`. Set it before your first migration; renaming constraints later needs its own migration.

`Mapped[...]` **and** `mapped_column`**.** SQLAlchemy 2.0-style typing. `Mapped[str]` means `NOT NULL`, `Mapped[str | None]` means nullable, and mypy understands both with no plugin.

### Step 7 — The lifespan creates and disposes the engine: `app/main.py`

M0's lifespan logged and did nothing else. Now it owns the engine. The whole file:

```python
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.db import create_engine, create_sessionmaker
from app.core.logging import configure_logging

logger = logging.getLogger("folio")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    # --- startup ---
    engine = create_engine(settings)
    app.state.engine = engine
    app.state.sessionmaker = create_sessionmaker(engine)
    logger.info(
        "startup: %s %s (%s)", settings.app_name, settings.app_version, settings.environment
    )

    yield

    # --- shutdown ---
    await engine.dispose()
    logger.info("shutdown: %s (database pool closed)", settings.app_name)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        openapi_url=settings.openapi_url or None,
        lifespan=lifespan,
    )
    app.state.settings = settings

    # If a caller passed its own Settings (tests do), make every Depends(get_settings)
    # resolve to that same object instead of the cached global one.
    # `async def`, not a lambda: FastAPI runs sync dependencies in the threadpool (M1 lab).
    async def _settings_override() -> Settings:
        return settings

    app.dependency_overrides[get_settings] = _settings_override

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)
    return app


app = create_app()
```

What changed and why:

- **The engine is created in the lifespan, not at import time.** `create_app()` runs when `commands/generate_openapi.py` exports the schema, and when tests build apps that never touch the database. Neither should need a running Postgres. `create_async_engine` doesn't connect yet anyway (the first connection opens on first use), but keeping it in the lifespan keeps the rule simple: process-wide resources are created before `yield` and destroyed after it.
- `**app.state.engine` and `app.state.sessionmaker`**: the plan's choice. Dependencies read them through `request.app.state` (step 8).
- `**await engine.dispose()**` closes every pooled connection on shutdown. Without it, Postgres sees connections vanish when the process dies and logs `unexpected EOF on client connection`. In M9 this is part of graceful shutdown on `SIGTERM`.
- **The settings override is now an** `async def`**.** M0 used `lambda: settings`. That works, but a lambda is a *sync* callable, and FastAPI runs every sync dependency in the threadpool. Part F shows why that matters: when the threadpool is full, even `async def` routes that depend on settings have to wait for a free thread. Keep this in mind; the lab makes it concrete.

The startup does not check that Postgres is reachable, on purpose. If the database is down, the process should still start, answer `/healthz` and report `not_ready` on `/readyz`. Crashing on startup would put ECS into a restart loop for a problem that restarting can't fix.

### Step 8 — Session and engine dependencies: `app/api/deps.py`

```python
"""Reusable FastAPI dependencies, exposed as Annotated aliases."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings

SettingsDep = Annotated[Settings, Depends(get_settings)]


async def get_engine(request: Request) -> AsyncEngine:
    engine: AsyncEngine = request.app.state.engine
    return engine


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """One session per request: commit if the endpoint succeeded, roll back if it raised."""
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with sessionmaker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


EngineDep = Annotated[AsyncEngine, Depends(get_engine)]
# scope="function": commit runs when the endpoint returns, *before* the response is sent.
SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
```

This is "dependency injection with `yield`", the plan's headline topic for M1:

- **Code before** `yield` **is setup, code after is teardown.** FastAPI calls `get_session`, injects the yielded session into the route, and resumes the generator when the route is done.
- **Commit or roll back in one place.** If the route returns normally, the generator resumes after `yield` and commits. If the route raises (an `HTTPException` included), the exception is thrown *into* the generator at the `yield`, the `except` rolls back, and `raise` passes it on so FastAPI can still turn it into a response. Repositories and services never call `commit()`; they `flush()` when they need the database to do something now (step 18).
- `**async with sessionmaker() as session**` closes the session, returning its connection to the pool, however the block exits.
- **Why** `async def get_engine`**?** Same reason as the settings override in step 7: a sync `def` dependency would cost a threadpool round-trip for a one-line attribute read.
- **Typed locals** (`engine: AsyncEngine = request.app.state.engine`): `app.state` is untyped, so its attributes are `Any`. Annotating the local gives mypy, and you, a real type from there on.

`scope="function"` **is the subtle part.** FastAPI 0.121 added a `scope` to dependencies with `yield`:

| `scope` | When the code after `yield` runs | Consequence for `commit()` |
| --- | --- | --- |
| `"request"` (the default) | after the response has been sent | if the commit fails, the client has *already* received `201 Created` for data that was never saved |
| `"function"` | right after the endpoint function returns, before the response is sent | a failed commit becomes a `500`; the client is never told something succeeded when it didn't |

I verified this while writing the guide: with the default scope, a commit that raised still returned **201** to `curl`. You'll repeat that experiment in step 24. Commit-in-a-dependency is only honest with `scope="function"`. This is also the M7 lesson ("a request-scoped session stays open for the whole stream") arriving early, from a different angle.

> **NestJS analogy:** this is a request-scoped provider plus an interceptor that wraps the handler in a transaction, written as one generator function.

### Step 9 — A real readiness check: `app/api/health.py`

```python
"""Liveness and readiness probes."""

import asyncio
import logging
from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import text

from app.api.deps import EngineDep, SettingsDep

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])

READINESS_TIMEOUT_SECONDS = 2.0


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, Literal["ok", "error"]]


@router.get("/healthz")
async def healthz(settings: SettingsDep) -> HealthResponse:
    """Liveness: 200 while the process can serve HTTP. Checks nothing external."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
    )


@router.get(
    "/readyz",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
async def readyz(engine: EngineDep, response: Response) -> ReadinessResponse:
    """Readiness: can this process serve traffic right now? Checks Postgres (Redis in M5)."""
    checks: dict[str, Literal["ok", "error"]] = {}
    try:
        async with asyncio.timeout(READINESS_TIMEOUT_SECONDS), engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception:
        logger.warning("readiness: postgres check failed", exc_info=True)
        checks["postgres"] = "error"

    if all(result == "ok" for result in checks.values()):
        return ReadinessResponse(status="ready", checks=checks)
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(status="not_ready", checks=checks)
```

- **It uses the engine, not a session.** A readiness probe has no unit of work; `engine.connect()` borrows one pooled connection and returns it.
- `**asyncio.timeout(2.0)**` (Python 3.11+). Without a timeout, a database that accepts TCP but never answers would hang the probe, and the load balancer's probe would time out instead of getting a clear `503`.
- `**except Exception`** is deliberately broad here: *any* failure means "not ready". The log line keeps the details.
- `**response: Response**`: FastAPI injects a response object you can set the status code on, while you still return a typed model. `responses={503: ...}` documents the second status in OpenAPI, so the frontend types know `/readyz` can return 503.
- `**checks: dict[str, Literal["ok", "error"]]**`: tighter than M0's `dict[str, str]`. The generated TypeScript becomes `{ [key: string]: "ok" | "error" }`.
- `/healthz` is unchanged and still touches nothing external. The test in step 23 proves it stays `200` while Postgres is unreachable.

**Checkpoint** (Postgres running from step 2):

```bash
uv run fastapi dev app/main.py
# INFO     folio: startup: Folio API 0.1.0 (local)

curl -s localhost:8000/readyz
# {"status":"ready","checks":{"postgres":"ok"}}
```

Now stop Postgres and ask again:

```bash
docker compose stop postgres
curl -s -w ' -> %{http_code}\n' localhost:8000/readyz
# {"status":"not_ready","checks":{"postgres":"error"}} -> 503
curl -s -w ' -> %{http_code}\n' localhost:8000/healthz
# {"status":"ok",...} -> 200
docker compose start postgres
```

Press `Ctrl-C` and look for `shutdown: Folio API (database pool closed)`.

---

## Part C — Models and the first migration

### Step 10 — Domain errors and password hashing

`app/core/errors.py`:

```python
"""Domain errors. Services raise these; routers translate them to HTTP status codes."""


class DomainError(Exception):
    """Base class for errors that describe a broken business rule, not a bug."""


class NotFoundError(DomainError):
    pass


class ConflictError(DomainError):
    pass
```

Services must not import FastAPI (the layer rule), so they can't raise `HTTPException`. They raise these instead, and routers map them to `404` and `409`. M3 replaces the per-router mapping with one exception handler that returns RFC 9457 problem+json.

`app/core/security.py`:

```python
"""Password hashing. M2 adds verification and JWTs here."""

from pwdlib import PasswordHash

# Argon2id with pwdlib's recommended parameters.
password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hash.hash(password)
```

Argon2 is deliberately slow and memory-hungry, which is what makes stolen hashes expensive to crack. On an M-series Mac one hash takes about **20 ms of CPU**. Hold on to that number: it's why step 19 runs the hash in a thread.

### Step 11 — The tenant model: `app/modules/tenants/models.py`

Create both domain packages first:

```bash
mkdir -p app/modules/tenants app/modules/users
touch app/modules/tenants/__init__.py app/modules/users/__init__.py
```

```python
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Tenant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A workspace. Every tenant-owned row in Folio points at one of these."""

    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(100))
```

The mixins come before `Base` in the class list. Python's method resolution order makes the mixins' columns part of the mapped class; `Base` must be last.

### Step 12 — The user model: `app/modules/users/models.py`

```python
import uuid
from enum import StrEnum

from sqlalchemy import Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Role(StrEnum):
    ADMIN = "admin"
    MEMBER = "member"


class Tier(StrEnum):
    FREE = "free"
    PRO = "pro"


def _enum_column(enum_cls: type[StrEnum], name: str) -> Enum:
    """A VARCHAR + CHECK constraint storing the enum's *values* ("admin"), not names."""
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda e: [member.value for member in e],
    )


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(320), unique=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_enum_column(Role, "role"), default=Role.MEMBER)
    tier: Mapped[Tier] = mapped_column(_enum_column(Tier, "tier"), default=Tier.FREE)
```

Decisions worth understanding:

- `**tenant_id` with `ondelete="CASCADE"` and `index=True`**: deleting a tenant deletes its users in the database, and "all users of tenant X" (every M3 query) uses the index. Postgres does **not** index foreign keys automatically, unlike MySQL.
- `**email` is globally unique**, not unique per tenant: M2 logs in with `OAuth2PasswordRequestForm`, which sends only a username and a password. To find the user, the email alone must identify them.
- `**String(320)**`: the maximum length of an email address.
- **Enums as** `VARCHAR` **+** `CHECK`**, not Postgres native** `ENUM` **types.** `native_enum=False` stores `role` as `varchar(20)`; `create_constraint=True` adds `CHECK (role IN ('admin','member'))`. Native enums have two traps:
  1. Adding a value needs `ALTER TYPE ... ADD VALUE`, which autogenerate doesn't write for you.
  2. Alembic's autogenerated downgrade drops the table but **not** the type. I tested this: after `downgrade base`, `\dT` still lists `role` and `tier`, and the next `upgrade head` fails with `type "role" already exists`. That breaks this milestone's first "Done when" check.

  Write this trade-off down as ADR 0003 (step 30).
- `**values_callable**`: by default SQLAlchemy stores an enum's *names* (`"ADMIN"`). This makes it store the *values* (`"admin"`), which is what the API returns and what you'll read in `psql`.
- `**StrEnum**` (Python 3.11+): `Role.ADMIN == "admin"` is `True`, it serialises as `"admin"` in JSON, and FastAPI shows it in OpenAPI as `enum: ["admin", "member"]`. The TypeScript type becomes `"admin" | "member"`.
- **Role and tier live on the user**, as the plan specifies (they go into the JWT in M2). M3 lets an admin switch tiers.
- **No** `relationship()` between `Tenant` and `User` yet. With async sessions, lazy-loaded relationships fail at runtime (`MissingGreenlet`). When you add one later, add it with `lazy="raise"` so a forgotten eager load fails loudly in tests, not quietly in production.

### Step 13 — The model registry: `app/models.py`

```python
"""Import every model so Base.metadata knows all tables (Alembic reads this)."""

from app.core.db import Base
from app.modules.tenants.models import Tenant
from app.modules.users.models import User

__all__ = ["Base", "Tenant", "User"]
```

A model class only registers its table on `Base.metadata` when its module is **imported**. Alembic's autogenerate compares the database to `Base.metadata`, so a model nobody imports is invisible to it, and you get an empty migration. This file is the one place that imports them all. Each new domain (documents in M5, usage in M12) adds a line here.

### Step 14 — Initialise Alembic

```bash
uv run alembic init -t async alembic
```

This creates `alembic.ini`, `alembic/env.py`, `alembic/script.py.mako` and `alembic/versions/`. The `-t async` template's `env.py` runs migrations through an async engine, so it works with your `postgresql+asyncpg://` URL. (`alembic list_templates` also shows `pyproject` templates that keep config in `pyproject.toml`; this guide keeps the classic `alembic.ini`, which matches most documentation.)

Edit four things in `alembic.ini`:

**1. File names that sort by date.** Uncomment the first `file_template` line:

```ini
file_template = %%(year)d_%%(month).2d_%%(day).2d_%%(hour).2d%%(minute).2d-%%(rev)s_%%(slug)s
```

Migration files become `2026_12_08_1813-d735239b93dc_create_tenants_and_users.py`, so `ls` lists them in creation order. The order Alembic *applies* them in comes from `down_revision`, never from the file name.

**2. UTC dates inside migration files.** Uncomment and set:

```ini
timezone = UTC
```

**3. No URL in the ini file.** Replace the `sqlalchemy.url = driver://...` line with:

```ini
# Left empty on purpose: alembic/env.py reads DATABASE_URL from app Settings.
sqlalchemy.url =
```

One source of truth for the URL (Settings), and no credentials in a committed file.

**4. Format new migrations with ruff.** In the `[post_write_hooks]` section, add:

```ini
[post_write_hooks]
hooks = ruff_fix, ruff_format
ruff_fix.type = module
ruff_fix.module = ruff
ruff_fix.options = check --fix REVISION_SCRIPT_FILENAME
ruff_format.type = module
ruff_format.module = ruff
ruff_format.options = format REVISION_SCRIPT_FILENAME
```

Autogenerated code is not ruff-clean (long lines, old typing imports). Without this hook, every new migration would fail `make lint` and the pre-commit hook. `type = module` runs `python -m ruff` from the same venv, so it uses the ruff version pinned in `uv.lock`.

Leave `prepend_sys_path = .` as it is: it puts `fastapi_backend/` on `sys.path`, which is what lets `env.py` import `app`.

### Step 15 — The migration environment: `alembic/env.py`

Replace the generated file with:

```python
"""Alembic migration environment, async flavour.

The database URL comes from the app's Settings (DATABASE_URL / .env) unless the caller
already set sqlalchemy.url on the Config, which is what the tests do.
"""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import get_settings
from app.models import Base

config = context.config

if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

if not config.get_main_option("sqlalchemy.url"):
    url = get_settings().database_url.get_secret_value()
    # configparser treats % as interpolation, so a password containing % must be doubled.
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))

# Autogenerate compares the database against this metadata.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """`alembic upgrade head --sql`: print the SQL instead of running it."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,  # a one-off process: no pool to keep around
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

What to notice:

- `**from app.models import Base**`: importing the registry from step 13 is what makes autogenerate see your tables.
- **The URL comes from Settings** unless something already set `sqlalchemy.url`. The CLI leaves it empty, so it reads `DATABASE_URL`/`.env`. The tests (step 21) set it to the testcontainer's URL first. In M10, the one-off ECS migration task gets `DATABASE_URL` from its environment, and nothing in this file changes.
- `**configure_logger**` lets tests skip `fileConfig()`, which would otherwise replace pytest's log handlers.
- `**connection.run_sync(do_run_migrations)**`: Alembic's migration API is synchronous. `run_sync` hands a sync-looking `Connection` to the function, while the actual I/O still goes through asyncpg. This is SQLAlchemy's async bridge (greenlet) doing its job.
- `**NullPool**`: a migration run opens one connection and exits; a pool would only delay shutdown.
- `**compare_server_default=True**` makes `alembic check` and autogenerate notice when a column's `server_default` changes. It is off by default.
- **Offline mode** (`--sql`) prints the SQL a migration would run, without a database. That's useful for reviewing what a migration will do to production.

`env.py` is outside `app/`, so mypy doesn't check it (`files = ["app"]`), but ruff lints it.

### Step 16 — Autogenerate the first migration, then read it

Postgres must be running (`make up`).

```bash
uv run alembic revision --autogenerate -m "create tenants and users"
# INFO  [alembic.autogenerate.compare] Detected added table 'tenants'
# INFO  [alembic.autogenerate.compare] Detected added table 'users'
# INFO  [alembic.autogenerate.compare] Detected added index 'ix_users_tenant_id' on '('tenant_id',)'
#   Generating .../alembic/versions/2026_12_08_1813-d735239b93dc_create_tenants_and_users.py ...  done
# Running post write hook 'ruff_fix' ...
# Running post write hook 'ruff_format' ...
```

**Read every line of the generated file.** The plan's warning ("autogenerate misses extensions and renames: read every migration") is about this moment. You should see:

- `op.create_table("tenants", ...)` with `id`, `name`, `created_at`, `updated_at` in that order (thanks to `sort_order`), and `server_default=sa.text("now()")` on the timestamps.
- `op.create_table("users", ...)` with `sa.Enum("admin", "member", name="role", native_enum=False, create_constraint=True, length=20)`, a `ForeignKeyConstraint(... name=op.f("fk_users_tenant_id_tenants"), ondelete="CASCADE")` and `UniqueConstraint("email", name=op.f("uq_users_email"))`. The names come from your naming convention.
- `op.create_index(op.f("ix_users_tenant_id"), ...)`.
- A `downgrade()` that drops the index and both tables in reverse order.

What you will **not** see is the extension: autogenerate compares tables, columns, indexes and constraints, and knows nothing about extensions. Add it by hand. Edit `upgrade()` and `downgrade()` so they start and end like this:

```python
def upgrade() -> None:
    """Upgrade schema."""
    # Hand-written: autogenerate never emits extensions. pgvector's `vector` type is used
    # from M5; enabling it in the first migration is what the brief asks for.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table(
        "tenants",
        ...  # leave the generated code as it is
    )
    ...
    # ### end Alembic commands ###


def downgrade() -> None:
    """Downgrade schema."""
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_index(op.f("ix_users_tenant_id"), table_name="users")
    op.drop_table("users")
    op.drop_table("tenants")
    # ### end Alembic commands ###

    op.execute("DROP EXTENSION IF EXISTS vector")
```

The extension is created first (later tables in M5 will use its type) and dropped last (after anything that could depend on it). The `IF [NOT] EXISTS` guards make the statements safe to re-run.

> **Why the plan says this is "the brief's required migration":** it creates the users table *and* enables pgvector. On RDS in M10, the same line enables the extension. RDS allows `CREATE EXTENSION vector` for the master user, so no console step is needed.

### Step 17 — Upgrade, inspect, downgrade (first "Done when")

**Upgrade:**

```bash
uv run alembic upgrade head
# INFO  [alembic.runtime.migration] Running upgrade  -> d735239b93dc, create tenants and users
uv run alembic current
# d735239b93dc (head)
```

**Inspect what was built:**

```bash
docker compose exec postgres psql -U folio -d folio -c '\dx' -c '\d users'
```

```text
 vector  | 0.8.x   | public     | vector data type and ivfflat and hnsw access methods

                            Table "public.users"
     Column      |           Type           | Nullable | Default
-----------------+--------------------------+----------+---------
 id              | uuid                     | not null |
 tenant_id       | uuid                     | not null |
 email           | character varying(320)   | not null |
 hashed_password | character varying(255)   | not null |
 role            | character varying(20)    | not null |
 tier            | character varying(20)    | not null |
 created_at      | timestamp with time zone | not null | now()
 updated_at      | timestamp with time zone | not null | now()
Indexes:
    "pk_users" PRIMARY KEY, btree (id)
    "ix_users_tenant_id" btree (tenant_id)
    "uq_users_email" UNIQUE CONSTRAINT, btree (email)
Check constraints:
    "ck_users_role" CHECK (role::text = ANY (ARRAY['admin'::character varying, 'member'::character varying]::text[]))
    "ck_users_tier" CHECK (tier::text = ANY (ARRAY['free'::character varying, 'pro'::character varying]::text[]))
Foreign-key constraints:
    "fk_users_tenant_id_tenants" FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
```

Notice that `id`, `role` and `tier` have **no** database default: `uuid.uuid4`, `Role.MEMBER` and `Tier.FREE` are Python-side defaults, applied by SQLAlchemy at INSERT time. Only `created_at` and `updated_at` have database defaults. That's a deliberate split: a row inserted with raw SQL must provide an id and role explicitly.

**Is the model in sync with the migrations?**

```bash
uv run alembic check
# No new upgrade operations detected.
```

`alembic check` runs autogenerate and fails if it would produce anything. Step 22 turns it into a test, so CI fails when someone changes a model and forgets the migration.

**Downgrade to nothing:**

```bash
uv run alembic downgrade base
# INFO  [alembic.runtime.migration] Running downgrade d735239b93dc -> , create tenants and users
docker compose exec postgres psql -U folio -d folio -c '\dt' -c '\dx'
#  public | alembic_version | table | folio      ← only Alembic's bookkeeping table, now empty
#  plpgsql | ...                                 ← vector is gone
```

Then go back up: `uv run alembic upgrade head`. That's the first "Done when" check. The `alembic_version` table stays after `downgrade base`; it holds no rows, so the database counts as empty.

**See the SQL without running it** (offline mode):

```bash
uv run alembic upgrade head --sql | head -30
# BEGIN;
# CREATE TABLE alembic_version (...);
# CREATE EXTENSION IF NOT EXISTS vector;
# CREATE TABLE tenants ( id UUID NOT NULL, name VARCHAR(100) NOT NULL, ...
```

**Makefile targets.** Add a migrations block to the root `Makefile` (after the infrastructure block):

```make
# ---------- migrations ----------
.PHONY: migrate migration downgrade
migrate: ## Apply all migrations (alembic upgrade head)
	cd $(BACKEND_DIR) && uv run alembic upgrade head

migration: ## Autogenerate a migration: make migration m="add documents"
	@test -n "$(m)" || (echo 'usage: make migration m="what changed"' && exit 1)
	cd $(BACKEND_DIR) && uv run alembic revision --autogenerate -m "$(m)"

downgrade: ## Undo the most recent migration
	cd $(BACKEND_DIR) && uv run alembic downgrade -1
```

Try `make db-reset`: it deletes the volume, starts a fresh Postgres and migrates it. That is the "`alembic upgrade head` builds an empty database" check, in one command.

**Try on purpose (optional, 10 min): the native-enum trap.** In `users/models.py`, change `native_enum=False` to `native_enum=True`. Run `make downgrade`, delete your migration file, and autogenerate it again (re-adding the extension lines). Now run `make migrate`, `make downgrade`, then `\dT` in psql: the `role` and `tier` types are still there. `make migrate` again fails with `DuplicateObjectError: type "role" already exists`. Clean up with `docker compose exec postgres psql -U folio -d folio -c 'DROP TYPE role; DROP TYPE tier;'`, then revert the model and the migration. This is the evidence for ADR 0003.

---

## Part D — DTOs, repositories, services, routers

### Step 18 — Tenants: schemas, repository, service, router

`app/modules/tenants/schemas.py`, the DTOs:

```python
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class TenantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class TenantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    created_at: datetime
```

- `**TenantCreate**` is what a client may send. It has no `id` or `created_at`: a client can't choose those. `max_length=100` matches `String(100)`, so a long name is a clean `422`, not a database error.
- `**TenantRead**` is what the API returns. `from_attributes=True` lets `TenantRead.model_validate(tenant)` read attributes from an ORM object (Pydantic v1 called this `orm_mode`).
- Two classes, not one, so the input and output shapes can evolve separately. Here `TenantRead` already omits `updated_at`.

`app/modules/tenants/repository.py`:

```python
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.tenants.models import Tenant


class TenantRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, tenant: Tenant) -> Tenant:
        self.session.add(tenant)
        await self.session.flush()  # sends the INSERT now, so DB defaults come back
        return tenant

    async def get(self, tenant_id: uuid.UUID) -> Tenant | None:
        return await self.session.get(Tenant, tenant_id)
```

`flush()` **vs** `commit()`**.** `session.add()` only puts the object in the unit of work; nothing has been sent to Postgres yet. `flush()` sends the pending INSERT inside the current transaction, which runs the Python-side defaults (`id`), fetches the server-side ones (`created_at`) through `RETURNING`, and surfaces constraint errors *now*. `commit()` makes the transaction permanent, and only `get_session` calls it. So a service can add a tenant and its first admin in one request and they commit or roll back together.

`session.get(Model, pk)` looks in the session's identity map first and only queries if the object isn't already loaded.

`app/modules/tenants/service.py`:

```python
import uuid

from app.core.errors import NotFoundError
from app.modules.tenants.models import Tenant
from app.modules.tenants.repository import TenantRepository
from app.modules.tenants.schemas import TenantCreate


class TenantService:
    def __init__(self, tenants: TenantRepository) -> None:
        self.tenants = tenants

    async def create(self, data: TenantCreate) -> Tenant:
        return await self.tenants.add(Tenant(name=data.name))

    async def get(self, tenant_id: uuid.UUID) -> Tenant:
        tenant = await self.tenants.get(tenant_id)
        if tenant is None:
            raise NotFoundError(f"tenant {tenant_id} not found")
        return tenant
```

The service is thin today. It exists so the router never touches a repository, and so M3's rules ("only an admin may…") have an obvious home. It takes the repository through its constructor, so a unit test could pass in a fake.

`app/modules/tenants/router.py`:

```python
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import SessionDep
from app.core.errors import NotFoundError
from app.modules.tenants.repository import TenantRepository
from app.modules.tenants.schemas import TenantCreate, TenantRead
from app.modules.tenants.service import TenantService

router = APIRouter(prefix="/tenants", tags=["tenants"])


async def get_tenant_service(session: SessionDep) -> TenantService:
    return TenantService(TenantRepository(session))


TenantServiceDep = Annotated[TenantService, Depends(get_tenant_service)]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_tenant(data: TenantCreate, service: TenantServiceDep) -> TenantRead:
    tenant = await service.create(data)
    return TenantRead.model_validate(tenant)


@router.get("/{tenant_id}")
async def get_tenant(tenant_id: uuid.UUID, service: TenantServiceDep) -> TenantRead:
    try:
        tenant = await service.get(tenant_id)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return TenantRead.model_validate(tenant)
```

- **A dependency chain**: `TenantServiceDep` → `get_tenant_service` → `SessionDep` → `get_session` → `app.state.sessionmaker`. FastAPI resolves the whole graph per request and caches each node, so two dependencies asking for `SessionDep` in one request get the **same** session. That's what lets `UserService` (step 19) use two repositories in one transaction.
- `**async def get_tenant_service**`: as with `get_engine`, a constructor call doesn't need a thread.
- `**TenantRead.model_validate(tenant)` inside the endpoint**: "a route never returns an ORM object". The conversion happens while the session is still open. With `scope="function"`, the session closes as soon as the function returns, before FastAPI serialises the response.
- `**tenant_id: uuid.UUID**`: FastAPI validates the path parameter, so `/tenants/not-a-uuid` is a `422` before your code runs.
- `**raise ... from exc**` keeps the original exception as `__cause__` in tracebacks. Ruff's `B904` asks for it.

### Step 19 — Users: schemas, repository, service, router

`app/modules/users/schemas.py`:

```python
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.modules.users.models import Role, Tier


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: Role = Role.MEMBER


class UserRead(BaseModel):
    """What the API returns. Note what is *not* here: hashed_password."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    email: EmailStr
    role: Role
    tier: Tier
    created_at: datetime
```

This pair is the strongest argument for DTOs. If a route returned the `User` ORM object, `hashed_password` would be one forgotten `response_model` away from every API response. `UserRead` makes leaking it impossible: the field doesn't exist. `EmailStr` uses `email-validator`, which `fastapi[standard]` already installed. `max_length=128` on the password puts a ceiling on hashing cost, so nobody can send a 10 MB "password".

> `tier` is not in `UserCreate`: a client can't choose to be Pro. M3 adds an admin-only route to switch it.

`app/modules/users/repository.py`:

```python
import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError
from app.modules.users.models import User


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, user: User) -> User:
        self.session.add(user)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            # The unique constraint on email is the real guard: a check-then-insert
            # in Python would still race with a concurrent request.
            raise ConflictError(f"email {user.email} is already registered") from exc
        return user

    async def get(self, user_id: uuid.UUID) -> User | None:
        return await self.session.get(User, user_id)

    async def get_by_email(self, email: str) -> User | None:
        result = await self.session.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    async def list_by_tenant(self, tenant_id: uuid.UUID) -> Sequence[User]:
        result = await self.session.scalars(
            select(User).where(User.tenant_id == tenant_id).order_by(User.created_at)
        )
        return result.all()
```

- **Let the database enforce uniqueness.** The tempting version is `if await get_by_email(...): raise ConflictError` and then insert. Two concurrent sign-ups with the same email can both pass that check. The unique constraint can't be raced, so the repository catches the `IntegrityError` it raises and translates it into a domain error. (`users` has only one unique constraint, so any `IntegrityError` here means a duplicate email. The service checks the tenant exists first, so the foreign key can't be the cause.)
- **2.0-style queries**: `select(User).where(...)` builds a statement; `session.execute()` returns rows, and `session.scalars()` returns the first column of each row, here `User` objects. No `session.query()`: that's the legacy 1.x API.
- `**get_by_email**` isn't used yet. M2's login needs it, and a repository is the right place for it.
- After the `IntegrityError`, the transaction is unusable. That's fine: `ConflictError` propagates, `get_session` rolls back, and the router returns `409`.

`app/modules/users/service.py`:

```python
import asyncio
import uuid
from collections.abc import Sequence

from app.core.errors import NotFoundError
from app.core.security import hash_password
from app.modules.tenants.repository import TenantRepository
from app.modules.users.models import User
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import UserCreate


class UserService:
    def __init__(self, users: UserRepository, tenants: TenantRepository) -> None:
        self.users = users
        self.tenants = tenants

    async def create(self, tenant_id: uuid.UUID, data: UserCreate) -> User:
        if await self.tenants.get(tenant_id) is None:
            raise NotFoundError(f"tenant {tenant_id} not found")
        # Argon2 is deliberately slow CPU work (~20 ms). Off the event loop it goes.
        hashed = await asyncio.to_thread(hash_password, data.password)
        user = User(
            tenant_id=tenant_id,
            email=data.email.lower(),
            hashed_password=hashed,
            role=data.role,
        )
        return await self.users.add(user)

    async def get(self, user_id: uuid.UUID) -> User:
        user = await self.users.get(user_id)
        if user is None:
            raise NotFoundError(f"user {user_id} not found")
        return user

    async def list_for_tenant(self, tenant_id: uuid.UUID) -> Sequence[User]:
        if await self.tenants.get(tenant_id) is None:
            raise NotFoundError(f"tenant {tenant_id} not found")
        return await self.users.list_by_tenant(tenant_id)
```

- `**await asyncio.to_thread(hash_password, ...)**`: 20 ms of CPU inside `async def` blocks the event loop, and every other request on the process waits. Fifty sign-ups at once would be a one-second stall. `to_thread` runs it in the default thread pool, and argon2's C code releases the GIL, so the work runs in parallel. Part F shows exactly what "blocks the event loop" costs. (Ruff's `ASYNC` rules catch `time.sleep`, but they can't know a library call is CPU-heavy. That part is on you.)
- `**email.lower()**`: `Ada@Example.com` and `ada@example.com` are the same person. Normalise before storing, so the unique constraint does the right thing.
- **Users depend on tenants, not the reverse.** `users.service` imports `tenants.repository`; nothing in `tenants` imports `users`. Keep cross-module imports one-directional.

`app/modules/users/router.py`:

```python
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import SessionDep
from app.core.errors import ConflictError, NotFoundError
from app.modules.tenants.repository import TenantRepository
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import UserCreate, UserRead
from app.modules.users.service import UserService

router = APIRouter(tags=["users"])


async def get_user_service(session: SessionDep) -> UserService:
    return UserService(UserRepository(session), TenantRepository(session))


UserServiceDep = Annotated[UserService, Depends(get_user_service)]


@router.post("/tenants/{tenant_id}/users", status_code=status.HTTP_201_CREATED)
async def create_user(tenant_id: uuid.UUID, data: UserCreate, service: UserServiceDep) -> UserRead:
    try:
        user = await service.create(tenant_id, data)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return UserRead.model_validate(user)


@router.get("/tenants/{tenant_id}/users")
async def list_users(tenant_id: uuid.UUID, service: UserServiceDep) -> list[UserRead]:
    try:
        users = await service.list_for_tenant(tenant_id)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [UserRead.model_validate(u) for u in users]


@router.get("/users/{user_id}")
async def get_user(user_id: uuid.UUID, service: UserServiceDep) -> UserRead:
    try:
        user = await service.get(user_id)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return UserRead.model_validate(user)
```

Both repositories receive the **same** session (FastAPI caches `SessionDep` per request), so checking the tenant and inserting the user happen in one transaction. The `try/except` blocks are repetitive on purpose: you'll feel the duplication, and M3's single exception handler will feel like a relief.

> **These routes are temporary and wide open.** Anyone can list any tenant's users. That's acceptable on `localhost` for one milestone. M2 replaces `POST /tenants/{id}/users` with `/auth/register`, and M3 puts every route behind `get_current_user` and the tenant filter.

### Step 20 — Wire the routers and drive them with curl

`app/api/router.py`:

```python
"""Aggregates every router in the app. main.py includes only this one."""

from fastapi import APIRouter

from app.api import health
from app.modules.tenants.router import router as tenants_router
from app.modules.users.router import router as users_router

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(tenants_router)
api_router.include_router(users_router)
```

As M0 promised, `main.py` didn't change when a domain was added.

**Lint and type-check before running:**

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy
# All checks passed!
# Success: no issues found in 26 source files
```

**Run it** (`make up` and `make migrate` done):

```bash
uv run fastapi dev app/main.py
```

In another terminal:

```bash
B=http://localhost:8000

curl -s -X POST $B/tenants -H 'content-type: application/json' -d '{"name":"Acme"}'
# {"id":"7f2f...","name":"Acme","created_at":"2026-12-08T18:13:58.367770Z"}

TID=<paste the id>

curl -s -X POST $B/tenants/$TID/users -H 'content-type: application/json' \
  -d '{"email":"Ada@Example.com","password":"correct-horse","role":"admin"}'
# {"id":"3a83...","tenant_id":"7f2f...","email":"ada@example.com","role":"admin","tier":"free","created_at":"..."}

# same email again → 409
curl -s -w ' -> %{http_code}\n' -X POST $B/tenants/$TID/users -H 'content-type: application/json' \
  -d '{"email":"ada@example.com","password":"correct-horse"}'
# {"detail":"email ada@example.com is already registered"} -> 409

curl -s $B/tenants/$TID/users
# [{"id":"3a83...","email":"ada@example.com",...}]

curl -s -w ' -> %{http_code}\n' $B/tenants/00000000-0000-0000-0000-000000000000
# {"detail":"tenant 00000000-0000-0000-0000-000000000000 not found"} -> 404

curl -s -w ' -> %{http_code}\n' -X POST $B/tenants/$TID/users -H 'content-type: application/json' \
  -d '{"email":"nope","password":"short"}'
# {"detail":[{"type":"value_error","loc":["body","email"],...},{"type":"string_too_short","loc":["body","password"],...}]} -> 422
```

Look at what Postgres stored:

```bash
make psql
folio=# select email, left(hashed_password, 30), role, tier from users;
#       email      |              left              | role  | tier
#  ada@example.com | $argon2id$v=19$m=65536,t=3,p=4 | admin | free
```

The hash string records its own algorithm and parameters (`argon2id`, 64 MiB memory, 3 iterations, 4 lanes). That's how `pwdlib` will verify old hashes after you change parameters, and how M2 can rehash on login.

**Watch the SQL.** Set `DATABASE_ECHO=true` in `.env`, restart, and repeat the user `POST`. In the log you'll see `BEGIN (implicit)`, the `SELECT` for the tenant, the `INSERT INTO users ... RETURNING users.created_at, users.updated_at`, and `COMMIT`. Every statement in one transaction, committed by `get_session`. Set it back to `false`.

**Try on purpose: why** `flush()`**.** In `TenantRepository.add`, comment out `await self.session.flush()` and create a tenant. You get a 500, and the log shows:

```text
pydantic_core._pydantic_core.ValidationError: 2 validation errors for TenantRead
id
  UUID input should be a string, bytes or UUID object [type=uuid_type, input_value=None, ...]
created_at
  Input should be a valid datetime [type=datetime_type, input_value=None, ...]
```

Without a flush, no INSERT has happened yet when the router builds `TenantRead`, so neither the Python default (`id`) nor the server default (`created_at`) has run. The row *would* be inserted at commit, after the response had already failed. Restore the line.

---

## Part E — Tests against a real Postgres

The plan is firm on this: "real Postgres with pgvector in tests, not SQLite". SQLite has no `vector`, no `timestamptz`, a different `CHECK` behaviour and different locking. Tests that pass on SQLite prove little about Postgres.

### Step 21 — The test harness: `tests/conftest.py`

Replace the M0 `conftest.py`:

```python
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

POSTGRES_IMAGE = "pgvector/pgvector:pg17"  # same image as docker-compose.yml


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
async def app(settings: Settings) -> AsyncIterator[FastAPI]:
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
```

How the fixtures fit together:

```text
database_url  (session scope)  start pgvector container → alembic upgrade head → yield URL → stop container
   └── settings  (per test)    Settings(..., database_url=<container URL>)
         └── app  (per test)   create_app → LifespanManager (engine created) → yield → TRUNCATE → engine disposed
               └── client      httpx AsyncClient over ASGITransport, in memory, no network
```

- `scope="session"`: the container starts once per `pytest` run (about 2 s with the image cached), not per test. The first run also pulls the image.
- **Migrations, not** `Base.metadata.create_all()`**.** `create_all` would build the tables from the models and skip your migration (and the `vector` extension). Running `alembic upgrade head` tests the migrations on every run.
- **The fixture is sync on purpose.** `command.upgrade` runs `env.py`, which calls `asyncio.run()`. That is not allowed inside a running event loop, and anyio runs async fixtures inside one.
- `**driver="asyncpg"**` makes `get_connection_url()` return `postgresql+asyncpg://test:test@localhost:<random port>/test`. The random host port means tests never collide with your compose Postgres on 5432.
- `LifespanManager`: M0's note said "`ASGITransport` doesn't run the lifespan". Now the lifespan creates the engine, so tests need it to run. `asgi-lifespan` sends the ASGI startup and shutdown events around the test. Tests now use the **real** `lifespan`, `get_session` and engine, not overrides.
- **TRUNCATE after each test** gives every test an empty database. It's simple and obviously correct, but it costs a few milliseconds per test and doesn't work if tests ever run in parallel against one database. M2 replaces it with "each test runs inside a transaction that is rolled back", the plan's per-test rollback.
- `**testcontainers.community.postgres**` is the current import path in testcontainers 4.15. Older tutorials use `testcontainers.postgres`, which still works but warns that it is deprecated.

### Step 22 — Migration tests: `tests/test_migrations.py`

```python
"""The schema is owned by Alembic: these tests keep migrations and models honest."""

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
```

These three tests are your first "Done when" check, automated, so CI runs it on every push:

- `**test_models_match_migrations**`: add a column to `User` without a migration and this test fails with `New upgrade operations detected: [('add_column', ...)]`. Try it.
- **The stairway test**: `downgrade base` then `upgrade head`. With the native-enum trap from step 17, this test fails on the way back up. That's how you'd catch it in CI.
- `**inspect(sync_conn)**` must run on a sync connection, hence `run_sync`. It's the same async bridge `env.py` uses.

### Step 23 — Health, tenant and user tests

Update `tests/test_health.py`. The M0 readiness test expected `checks == {}`, and now the check is real:

```python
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
```

The 503 test swaps the engine for one pointing at port 1, where nothing listens, and puts the real engine back in `finally` so the fixture's TRUNCATE still works.

`tests/test_tenants.py`:

```python
import uuid

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.anyio


async def test_create_and_get_tenant(client: AsyncClient) -> None:
    created = await client.post("/tenants", json={"name": "Acme"})

    assert created.status_code == 201
    body = created.json()
    assert body["name"] == "Acme"
    uuid.UUID(body["id"])  # a real UUID
    assert body["created_at"]  # filled in by Postgres, returned by the flush

    fetched = await client.get(f"/tenants/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == body


async def test_unknown_tenant_is_404(client: AsyncClient) -> None:
    response = await client.get(f"/tenants/{uuid.uuid4()}")

    assert response.status_code == 404


async def test_tenant_name_is_validated(client: AsyncClient) -> None:
    response = await client.post("/tenants", json={"name": ""})

    assert response.status_code == 422
```

`tests/test_users.py`:

```python
import uuid

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.anyio


@pytest.fixture
async def tenant_id(client: AsyncClient) -> str:
    response = await client.post("/tenants", json={"name": "Acme"})
    tenant_id: str = response.json()["id"]
    return tenant_id


async def test_create_user_never_returns_the_password_hash(
    client: AsyncClient, tenant_id: str
) -> None:
    response = await client.post(
        f"/tenants/{tenant_id}/users",
        json={"email": "Ada@Example.com", "password": "correct-horse", "role": "admin"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "ada@example.com"  # normalised by the service
    assert body["role"] == "admin"
    assert body["tier"] == "free"  # model default
    assert body["tenant_id"] == tenant_id
    assert "password" not in body
    assert "hashed_password" not in body


async def test_duplicate_email_is_409(client: AsyncClient, tenant_id: str) -> None:
    payload = {"email": "ada@example.com", "password": "correct-horse"}
    first = await client.post(f"/tenants/{tenant_id}/users", json=payload)
    second = await client.post(f"/tenants/{tenant_id}/users", json=payload)

    assert first.status_code == 201
    assert second.status_code == 409


async def test_user_in_unknown_tenant_is_404(client: AsyncClient) -> None:
    response = await client.post(
        f"/tenants/{uuid.uuid4()}/users",
        json={"email": "ada@example.com", "password": "correct-horse"},
    )

    assert response.status_code == 404


async def test_invalid_payload_is_422(client: AsyncClient, tenant_id: str) -> None:
    response = await client.post(
        f"/tenants/{tenant_id}/users", json={"email": "nope", "password": "short"}
    )

    assert response.status_code == 422
    fields = {error["loc"][-1] for error in response.json()["detail"]}
    assert fields == {"email", "password"}


async def test_list_users_only_returns_that_tenants_users(client: AsyncClient) -> None:
    acme = (await client.post("/tenants", json={"name": "Acme"})).json()["id"]
    globex = (await client.post("/tenants", json={"name": "Globex"})).json()["id"]
    await client.post(
        f"/tenants/{acme}/users", json={"email": "a@acme.example", "password": "correct-horse"}
    )
    await client.post(
        f"/tenants/{globex}/users", json={"email": "g@globex.example", "password": "correct-horse"}
    )

    response = await client.get(f"/tenants/{acme}/users")

    assert response.status_code == 200
    assert [u["email"] for u in response.json()] == ["a@acme.example"]


async def test_get_user_by_id(client: AsyncClient, tenant_id: str) -> None:
    created = await client.post(
        f"/tenants/{tenant_id}/users",
        json={"email": "ada@example.com", "password": "correct-horse"},
    )
    user_id = created.json()["id"]

    response = await client.get(f"/users/{user_id}")

    assert response.status_code == 200
    assert response.json() == created.json()
```

> **Use** `example.com`**-style domains in test emails.** My first draft used `a@acme.test`, and the API returned `422`: `email-validator` rejects special-use domains such as `.test`, `.local` and `.localhost` by default. `.example` and `example.com` are reserved for documentation and accepted.

`test_list_users_only_returns_that_tenants_users` is a preview of M3's cross-tenant test. Here it checks a query filter; in M3 it becomes a security boundary.

### Step 24 — Run the suite

Docker must be running. Your compose Postgres doesn't need to be: tests use their own container.

```bash
uv run pytest
# tests/test_cors.py ...
# tests/test_health.py ....
# tests/test_lab.py ......          ← after Part F
# tests/test_migrations.py ...
# tests/test_settings.py ....
# tests/test_tenants.py ...
# tests/test_users.py ......
# 29 passed in 2.3s                 ← 23 before Part F; the first run also pulls the image
```

The M0 tests (`test_cors.py`, `test_settings.py`) still pass unchanged. They now go through the new `app` fixture, so they start the lifespan too, which is harmless.

`docker ps` during a run shows two containers: `pgvector/pgvector:pg17` and `testcontainers/ryuk`. Ryuk is a reaper. If pytest is killed before it can stop the database container, Ryuk removes it, so you never collect orphaned containers.

**Try on purpose: the dependency scope (10 min).** This is the experiment behind step 8's table. With the API running (`make dev-backend`):

1. In `app/api/deps.py`, add `raise RuntimeError("pretend the commit failed")` right after `await session.commit()`, and remove `, scope="function"` from `SessionDep`.
2. `curl -s -w ' -> %{http_code}\n' -X POST localhost:8000/tenants -H 'content-type: application/json' -d '{"name":"Scope test"}'`, which prints `{"id":...} -> 201`. The client was told "created", yet the dependency's teardown failed. With a real commit failure (a deferred constraint, a serialization error, a dropped connection), the row wouldn't exist.
3. Put `scope="function"` back and repeat: `Internal Server Error -> 500`.
4. Remove the `raise`.

With the default `"request"` scope, FastAPI runs the code after `yield` after the response has already started, so the error can't reach the client any more.

---

## Part F — The async physics lab

The lab answers one question with numbers: **what happens to a FastAPI process when a handler waits?** You'll measure three ways of waiting two seconds, 50 requests at a time.

### Step 25 — The lab endpoints: `app/api/lab.py`

```python
"""Async physics lab (M1). Three ways to wait two seconds. Never enabled outside `local`."""

import asyncio
import time

from fastapi import APIRouter

router = APIRouter(prefix="/lab", tags=["lab"], include_in_schema=False)

DELAY_SECONDS = 2


@router.get("/async-blocking")
async def async_blocking() -> dict[str, str]:
    """async def + time.sleep: blocks the event loop. Every other request waits."""
    time.sleep(DELAY_SECONDS)  # noqa: ASYNC251 -- the bug this lab demonstrates
    return {"kind": "async-blocking"}


@router.get("/async-awaiting")
async def async_awaiting() -> dict[str, str]:
    """async def + await asyncio.sleep: yields to the loop while it waits."""
    await asyncio.sleep(DELAY_SECONDS)
    return {"kind": "async-awaiting"}


@router.get("/sync-threadpool")
def sync_threadpool() -> dict[str, str]:
    """Plain def: FastAPI runs it in AnyIO's threadpool (40 threads by default)."""
    time.sleep(DELAY_SECONDS)
    return {"kind": "sync-threadpool"}
```

- `**include_in_schema=False**`: the lab never appears in `/docs` or `openapi.json`, so it can't leak into the frontend contract.
- `**# noqa: ASYNC251**`: ruff (rightly) flags `time.sleep` in `async def`. The `noqa` comment with a reason is how you say "I know, it's the point".

Wire it into `create_app()` in `app/main.py`. Add the import and two lines after `app.include_router(api_router)`:

```python
from app.api import lab
```

```python
    app.include_router(api_router)
    if settings.enable_lab and settings.environment == "local":
        app.include_router(lab.router)
    return app
```

Two conditions, so `ENABLE_LAB=true` copied into a prod environment by accident still does nothing.

Add a `lab` target to the `Makefile`, in the dev servers block (and add `lab` to that block's `.PHONY` line):

```make
lab: ## Run the API with the M1 async-lab endpoints enabled
	cd $(BACKEND_DIR) && ENABLE_LAB=true uv run fastapi dev app/main.py
```

And `tests/test_lab.py`:

```python
import pytest
from httpx import ASGITransport, AsyncClient

from app.api import lab
from app.core.config import Settings
from app.main import create_app

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lab, "DELAY_SECONDS", 0)


async def _get(settings: Settings, path: str) -> int:
    # No database involved, so no LifespanManager needed.
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        return (await client.get(path)).status_code


@pytest.mark.parametrize("path", ["async-blocking", "async-awaiting", "sync-threadpool"])
async def test_lab_routes_exist_when_enabled_locally(path: str) -> None:
    assert await _get(Settings(_env_file=None, enable_lab=True), f"/lab/{path}") == 200


async def test_lab_routes_are_off_by_default() -> None:
    assert await _get(Settings(_env_file=None), "/lab/async-awaiting") == 404


async def test_lab_routes_never_exist_outside_local() -> None:
    settings = Settings(_env_file=None, enable_lab=True, environment="prod")
    assert await _get(settings, "/lab/async-awaiting") == 404


def test_lab_routes_are_hidden_from_openapi() -> None:
    app = create_app(Settings(_env_file=None, enable_lab=True))

    assert not any(path.startswith("/lab") for path in app.openapi()["paths"])
```

`monkeypatch.setattr(lab, "DELAY_SECONDS", 0)` works because the handlers read the module-level constant when they run, so the tests take milliseconds, not seconds. These tests don't use the `client` fixture, so they don't need Docker.

### Step 26 — Run the load tests

Install a load generator. [oha](https://github.com/hatoo/oha) is a small Rust tool and needs no config:

```bash
brew install oha
```

(`hey` works too: `hey -n 50 -c 50 -t 0 <url>`. The `-t 0` matters, because hey's default 20 s timeout turns the slowest test into errors.)

Start the API with the lab enabled (one Uvicorn process, as `fastapi dev` always runs):

```bash
make lab
```

In a second terminal, run each experiment: 50 requests, all 50 at once.

```bash
oha -n 50 -c 50 --no-tui http://localhost:8000/lab/async-awaiting
oha -n 50 -c 50 --no-tui http://localhost:8000/lab/sync-threadpool
oha -n 50 -c 50 --no-tui http://localhost:8000/lab/async-blocking     # takes ~100 s
```

For each run, write down oha's **Total**, **Fastest** and **Slowest**. While `async-blocking` runs, open a third terminal and probe the health check:

```bash
curl -s -o /dev/null -w 'healthz: %{time_total}s\n' localhost:8000/healthz
```

Here is what I measured on an M-series Mac. Yours should land within a few percent:

| Endpoint | Total (50 requests) | Fastest | Slowest | `/healthz` during the run |
| --- | --- | --- | --- | --- |
| `async def` + `await asyncio.sleep(2)` | **2.06 s** | 2.01 s | 2.05 s | ~1 ms |
| `def` + `time.sleep(2)` | **4.05 s** | 2.03 s | 4.04 s | ~1 ms |
| `async def` + `time.sleep(2)` | **100.25 s** | 2.02 s | 100.24 s | **~9 s** (waits for the blocking request ahead of it) |

Create `docs/milestones/m1-async-lab.md` with your own table and your explanation from step 27. Writing the explanation yourself is the second "Done when" check.

### Step 27 — Explain the three numbers (second "Done when")

One Uvicorn process has **one event loop** (one thread running all `async def` code, switching between tasks only at `await`) and **one threadpool** of 40 threads (AnyIO's default `CapacityLimiter(40)`), where FastAPI runs every plain `def` endpoint *and every plain* `def` *dependency*.

**1.** `async-awaiting`**, 2 s: the non-blocking await.** `await asyncio.sleep(2)` hands control back to the event loop, which registers a timer and moves on to the next request. All 50 handlers are "sleeping" at the same time and all wake about 2 s later. Waiting costs nothing. This is how asyncpg queries, httpx calls and LLM streams behave: every `await` on I/O is a chance for other requests to run.

**2.** `sync-threadpool`**, 4 s: the threadpool of 40.** FastAPI sees a plain `def` and runs it with `anyio.to_thread.run_sync`, which takes one of 40 tokens. The first 40 requests get a thread and finish at about 2 s. The other 10 queue for a token, start when the first batch releases theirs, and finish at about 4 s. The loop itself stays free, which is why `/healthz` answered instantly. Plain `def` is safe for blocking code, but concurrency is capped at 40 per process.

**3.** `async-blocking`**, 100 s: the blocked loop.** `time.sleep(2)` inside `async def` never yields. The event loop thread is stuck for 2 s, can't accept, read or answer anything else, then runs the next queued handler, which blocks again. 50 × 2 s = 100 s, and the slowest client waited the whole time. `/healthz`, which does nothing, waited ~9 s because it was queued behind blocking requests. On ECS (M10) this is the bug that makes health checks fail and containers restart under load. One blocking call in `async def` stalls **every** request on that process.

**The rule:**

| Your code… | Write it as | Because |
| --- | --- | --- |
| awaits async I/O (asyncpg, httpx, redis-py asyncio) | `async def` | waiting is free on the loop |
| calls blocking I/O (a sync SDK, `requests`, file reads with big files) | `def`, or `await asyncio.to_thread(...)` inside `async def` | it runs in the threadpool, max 40 at once |
| does real CPU work that releases the GIL (argon2, NumPy, torch) | `await asyncio.to_thread(...)` | threads run it in parallel |
| does pure-Python CPU work | a process pool or the Celery worker (M5) | threads still serialise on the GIL |

**Try on purpose: the threadpool tax on dependencies (5 min).** This is why step 7 replaced the `lambda` and step 8 made `get_engine` an `async def`. In `app/main.py`, temporarily change the override back to M0's version:

```python
    app.dependency_overrides[get_settings] = lambda: settings
```

Run `oha -n 50 -c 50 --no-tui http://localhost:8000/lab/sync-threadpool` and, while it runs, `curl -s -o /dev/null -w 'healthz: %{time_total}s\n' localhost:8000/healthz`. `/healthz` is an `async def` that does nothing, yet it now takes **~1.6 s**. I measured 1.62 s with the lambda and 0.002 s with the `async def` override. The lambda is a *sync dependency*, so FastAPI sends it to the threadpool, which is full of sleeping lab requests. `/healthz` waits for a thread just to read a cached object. Revert the change.

The lesson for the rest of Folio: **make trivial dependencies** `async def`, so a saturated threadpool can't stall routes that never needed a thread.

---

## Part G — Contract, CI, ADRs, PR, tag

### Step 28 — Regenerate the API contract

The new routes and the tighter `ReadinessResponse` change the OpenAPI schema. From the repo root:

```bash
make openapi
cd nextjs-frontend && pnpm typecheck && cd ..
git diff --stat nextjs-frontend/
#  nextjs-frontend/lib/api/schema.d.ts | 330 +++++++-
#  nextjs-frontend/openapi.json        | ...
```

`openapi.json` now lists `/tenants`, `/tenants/{tenant_id}`, `/tenants/{tenant_id}/users` and `/users/{user_id}`, but no `/lab/*` paths. The frontend still type-checks, because nothing in it uses the new routes yet. M2's login page will be the first.

`make openapi` doesn't need Postgres: `create_app()` builds the schema without running the lifespan. The pre-commit `openapi-contract` hook runs this for you whenever you commit a change under `fastapi_backend/app/`.

### Step 29 — CI

**No workflow change is needed.** The backend job runs `uv run pytest`, and GitHub's `ubuntu-latest` runners have Docker, so testcontainers starts the pgvector image there just as it does on your Mac. The first CI run pulls the image, which adds about 20–30 s.

What CI now proves on every push:

- the migration applies to an empty Postgres 17 with pgvector, downgrades to nothing and applies again;
- the models and migrations agree (`alembic check`);
- the API works against a real database;
- the contract job still sees an up-to-date `openapi.json`.

Push and watch:

```bash
make check                 # ruff, mypy, eslint, prettier, tsc, pytest: all locally first
git add -A
git commit -m "m1: data layer with async SQLAlchemy, Alembic and pgvector"
git push -u origin m1
gh run watch
```

> If you'd rather not depend on Docker in CI, the alternative is a GitHub Actions `services: postgres:` container plus a `TEST_DATABASE_URL` the fixture reads. That's more YAML and a second way to start the database. Testcontainers keeps "how tests get a database" in one place, `conftest.py`, for laptop and CI alike. Record whichever you choose in ADR 0004.

### Step 30 — Decision records

The plan asks for a five-line ADR each time you choose between two options. M1 made two real choices. Write them in your own words, using the template in `docs/adr/`.

`docs/adr/0003-store-enums-as-varchar-with-check.md`

- **Context:** `role` and `tier` have fixed values. Options: Postgres native `ENUM` types, or `VARCHAR` + `CHECK` (`native_enum=False, create_constraint=True`).
- **Decision:** VARCHAR + CHECK, with values (not names) stored via `values_callable`.
- **Consequences:** downgrades clean up fully (native types survived `downgrade base` and broke the next upgrade, which I reproduced in step 17). Adding a value is an ordinary constraint change in a migration. Costs a few bytes per row.
- **Revisit when:** a value set gets large, or another system reads the database and benefits from a real type.

`docs/adr/0004-test-against-real-postgres-with-testcontainers.md`

- **Context:** tests need a database. Options: SQLite in memory, the compose Postgres, a CI `services:` container, or testcontainers.
- **Decision:** testcontainers with the same `pgvector/pgvector:pg17` image as compose, one container per test session, migrated with Alembic, tables truncated after each test.
- **Consequences:** tests run the real migrations against the real engine and need only Docker, locally and in CI. They take about 2 s to start, and Docker must be running.
- **Revisit when:** the suite gets slow (M2 switches to per-test rollback), or tests need to run in parallel (one database per worker).

Optional third ADR, if you want the practice: **UUID primary keys** (uuid4 now, uuid7 once on Python 3.14) versus integer identities.

### Step 31 — README

Add the database workflow to the root `README.md`, under "Quick start":

```markdown
## Quick start

```bash
make install                                   # uv sync + pnpm install + git hooks
cp fastapi_backend/.env.example fastapi_backend/.env
cp nextjs-frontend/.env.example nextjs-frontend/.env.local
make up                                        # Postgres (pgvector) + Redis in Docker
make migrate                                   # alembic upgrade head
make dev
```

## Database

| Command | What it does |
| --- | --- |
| `make up` / `make down` | start / stop Postgres and Redis (data kept) |
| `make migrate` | apply all migrations |
| `make migration m="add documents"` | autogenerate a migration, then **read and edit it** |
| `make downgrade` | undo the last migration |
| `make db-reset` | delete the volume, recreate, migrate |
| `make psql` | psql shell in the container |

Tests start their own Postgres with testcontainers; Docker must be running.
```

Also add M1 to the README's milestone list, with a link to `docs/milestones/m1-async-lab.md`.

### Step 32 — PR, merge, tag

```bash
gh pr create --title "M1: data layer" --body-file - <<'EOF'
## What
- docker-compose: pgvector/pgvector:pg17 + redis
- Async SQLAlchemy engine/sessionmaker in the lifespan; `SessionDep` commits or rolls back (scope="function")
- tenants and users: models, DTOs, repositories, services, thin routers (temporary, unauthenticated)
- Alembic (async env.py); first migration enables pgvector and creates tenants + users
- /readyz checks Postgres with a 2 s timeout
- Tests on a pgvector testcontainer: migrations (head, check, stairway), health, tenants, users, lab
- Async physics lab + results in docs/milestones/m1-async-lab.md
- ADR 0003 (enums as VARCHAR+CHECK), ADR 0004 (testcontainers)

## Done when
- [x] `alembic upgrade head` builds an empty DB; `alembic downgrade base` cleans it (also tested in CI)
- [x] Lab numbers recorded and explained: 2 s (await), 4 s (threadpool of 40), 100 s (blocked loop)
- [x] CI green
EOF
```

After CI is green and you've reviewed your own diff in the GitHub UI:

```bash
gh pr merge --squash --delete-branch
git switch main && git pull
git tag -a m1 -m "M1: data layer"
git push origin m1
git diff m0 m1 --stat        # your progress, in numbers
```

---

## Final checklist

**Behaviour**

- [ ] `make up` starts Postgres and Redis, both `(healthy)`.
- [ ] `make db-reset` builds the schema from nothing; `alembic downgrade base` leaves only `alembic_version`; `\dx` shows `vector` at head and not at base.
- [ ] `/readyz` → `200 {"postgres":"ok"}` with Postgres up, `503` with it stopped, while `/healthz` stays `200`.
- [ ] `POST /tenants`, `POST /tenants/{id}/users`, `GET /tenants/{id}/users`, `GET /users/{id}` work, with `404`, `409` and `422` where expected.
- [ ] `psql` shows an `$argon2id$` hash; no API response contains `hashed_password`.
- [ ] API logs show `shutdown: … (database pool closed)` on `Ctrl-C`.

**Experiments**

- [ ] Lab run: three totals recorded (about 2 s, 4 s, 100 s) and `/healthz` measured during the blocking run.
- [ ] Lambda-override experiment: `/healthz` slowed down under threadpool load; reverted.
- [ ] Scope experiment: `201` with the default scope, `500` with `scope="function"`; reverted.
- [ ] Flush experiment: `ValidationError` on `id` and `created_at`; reverted.
- [ ] (Optional) Native-enum experiment: leftover types broke the second upgrade.

**Quality gates**

- [ ] `make check` passes (29 pytest tests).
- [ ] Adding a column to a model without a migration makes `test_models_match_migrations` fail.
- [ ] `make openapi` produces no diff after you commit; `pnpm typecheck` passes.
- [ ] CI green on the PR.

**Repo hygiene**

- [ ] `.env` is not committed; `.env.example` has `DATABASE_URL`, `DATABASE_ECHO`, `ENABLE_LAB`.
- [ ] `alembic.ini` has an empty `sqlalchemy.url` (no credentials committed).
- [ ] The migration file has the hand-written `CREATE EXTENSION` / `DROP EXTENSION` lines.
- [ ] ADR 0003 and 0004 written; `docs/milestones/m1-async-lab.md` written.
- [ ] PR merged, `m1` tag pushed.

**Can you explain…**

- [ ] the difference between `flush()` and `commit()`, and who calls each in Folio?
- [ ] why `get_session` uses `scope="function"`?
- [ ] why `expire_on_commit=False` and `eager_defaults=True` matter more with async than with sync SQLAlchemy?
- [ ] why the duplicate-email check is a caught `IntegrityError` and not a `SELECT` first?
- [ ] why tests run `alembic upgrade head` instead of `Base.metadata.create_all()`?
- [ ] the lab's three numbers, and why a sync *dependency* slowed down an `async` route?

---

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `docker compose up`: `Bind for 0.0.0.0:5432 failed: port is already allocated` | Another Postgres (Homebrew, Postgres.app) is on 5432. Stop it (`brew services stop postgresql`), or map `"5433:5432"` in compose and set `DATABASE_URL=...@localhost:5433/folio` in `.env`. |
| Alembic or the API: `ConnectionRefusedError: [Errno 61] Connect call failed ('127.0.0.1', 5432)` | Postgres isn't running. `make up`. |
| `asyncpg.exceptions.InvalidPasswordError` | The volume was created earlier with different credentials; `POSTGRES_*` only apply to a fresh volume. `make db-reset` (deletes local data). |
| pytest: `docker.errors.DockerException: Error while fetching server API version` | Docker isn't running. Start Docker Desktop. With Colima, export `DOCKER_HOST=unix://$HOME/.colima/default/docker.sock` and `TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE=/var/run/docker.sock`. |
| `alembic revision --autogenerate` creates an empty migration | The models aren't imported: check `app/models.py` imports every model, and `env.py` imports `Base` from `app.models`. |
| `Target database is not up to date` when autogenerating | Apply existing migrations first: `make migrate`. Autogenerate diffs against the *current* database. |
| `ModuleNotFoundError: No module named 'app'` from alembic | Run alembic from `fastapi_backend/` (or via `make`); `prepend_sys_path = .` is relative to `alembic.ini`. |
| `ValueError: invalid interpolation syntax` from alembic | A `%` in the database password. `env.py` doubles it to `%%`; make sure you kept that `.replace("%", "%%")`. |
| `sqlalchemy.exc.MissingGreenlet: greenlet_spawn has not been called` | An attribute was lazy-loaded outside `await`: an expired attribute (check `expire_on_commit=False`, `eager_defaults=True`) or a lazy relationship. Load what you need explicitly, before the session closes. |
| `RuntimeError: asyncio.run() cannot be called from a running event loop` | You called an Alembic `command.*` from an `async def` test or fixture. Keep those tests sync (step 22). |
| `DuplicateObjectError: type "role" already exists` | Leftover native enum types. `DROP TYPE role; DROP TYPE tier;` and use `native_enum=False`. |
| `422` for a valid-looking email such as `a@acme.test` | `email-validator` rejects special-use domains (`.test`, `.local`, `.localhost`). Use `example.com` or `.example`. |
| ruff `I001` on `from alembic import ...` | ruff thinks `alembic` is first-party because of the `alembic/` folder. Add `known-third-party = ["alembic"]` (step 4). |
| Newly generated migration fails `make lint` | The `[post_write_hooks]` section in `alembic.ini` is missing or misspelled. Run `uv run ruff check --fix alembic && uv run ruff format alembic` once by hand. |
| `asyncpg.exceptions._base.InterfaceError: cannot perform operation: another operation is in progress` | One `AsyncSession` used by two tasks at once (for example inside `asyncio.gather`). A session isn't safe for concurrent use; run the queries one after another, or give each task its own session. |
| Tests leave rows behind / see other tests' rows | A test bypassed the `app` fixture, so TRUNCATE didn't run. Use the `client` fixture, or add your new table to the TRUNCATE list. |
| `oha`: `command not found` | `brew install oha`, or use `hey -n 50 -c 50 -t 0 <url>`. |

---

## Concepts you met in M1

| Concept | Where | Node/TS mental model | The Python/FastAPI twist |
| --- | --- | --- | --- |
| Local infra in compose | `docker-compose.yml`, `make up` | same | `--wait` + healthchecks remove startup races |
| Engine vs session | `core/db.py` | `pg.Pool` vs a transaction | the session is a unit of work that tracks objects, not just a connection |
| Async ORM | `AsyncSession`, `select()`, `scalars()` | Prisma / Drizzle | implicit I/O (lazy loads, expired attributes) is forbidden: `MissingGreenlet` |
| `flush` vs `commit` | repositories vs `get_session` | — | flush sends SQL inside the transaction; commit ends it |
| Dependency injection with `yield` | `get_session` | NestJS request-scoped provider + interceptor | teardown sees the endpoint's exception; `scope="function"` decides when it runs |
| Dependency chains and caching | `TenantServiceDep → SessionDep` | Nest provider graph | one session per request, shared by every dependency that asks for it |
| DTOs vs models | `schemas.py` vs `models.py` | Zod schema vs Prisma model | `from_attributes=True` + `model_validate()`; the DTO decides what leaks |
| Migrations | Alembic, `env.py`, autogenerate | `prisma migrate dev` | autogenerate is a draft: extensions, renames and data moves are hand-written |
| Schema drift check | `alembic check`, stairway test | `prisma migrate diff` | run them as tests so CI enforces them |
| Constraint naming | `MetaData(naming_convention=...)` | — | set it before the first migration |
| Enums in Postgres | `native_enum=False` + `CHECK` | Prisma enums | native types aren't dropped by autogenerated downgrades |
| Uniqueness under concurrency | catch `IntegrityError` | catch `P2002` | the database constraint is the guard; the error becomes a domain `ConflictError` |
| Readiness | `/readyz` with `SELECT 1` and a timeout | k8s readiness probe | liveness stays dependency-free |
| Real-DB tests | testcontainers + `LifespanManager` | testcontainers-node | session-scoped container, migrations on startup, TRUNCATE per test |
| Async physics | the lab | event loop + libuv threadpool | one loop, 40 threads; `def` routes *and* `def` dependencies use the threadpool |
| Offloading CPU work | `asyncio.to_thread(hash_password)` | `worker_threads` | helps only when the library releases the GIL |

**Next up: M2 · Authentication.** You'll add `/auth/token` with `OAuth2PasswordRequestForm`, PyJWT access tokens, rotating refresh tokens in a `refresh_tokens` table (your second migration), `get_current_user` on top of `SessionDep`, and replace the TRUNCATE in `conftest.py` with a per-test transaction rollback.
