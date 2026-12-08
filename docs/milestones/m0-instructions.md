# M0 · Toolchain and walking skeleton: step-by-step

> **Goal:** a FastAPI app and a Next.js app that talk to each other, with lint, types and CI green from day one.
>
> **Time:** about 1 week at 8–10 h. Parts A–D are about 5 h; Parts E–G are about 3 h.
>
> **Done when:**
>
> 1. `uv run fastapi dev` plus `pnpm dev` shows **"API healthy"** in the browser.
> 2. CI is green on GitHub.
> 3. Renaming a response field in Python breaks the TypeScript build.

Every command and code block in this guide was run end to end on Dec 7, 2026 with uv 0.11, Python 3.13, FastAPI 0.165, Node 24, pnpm 12 and Next.js 16.5. If a newer tool version prints something slightly different, the steps still apply.

---

## Table of contents

- [How this repo differs from the plan and from the template](#how-this-repo-differs-from-the-plan-and-from-the-template)
- [What you will have at the end](#what-you-will-have-at-the-end)
- [Part A — Prerequisites and repo setup](#part-a--prerequisites-and-repo-setup) (steps 1–3)
- [Part B — Backend: FastAPI with uv](#part-b--backend-fastapi-with-uv) (steps 4–14)
- [Part C — Frontend: Next.js 16 with pnpm](#part-c--frontend-nextjs-16-with-pnpm) (steps 15–18)
- [Part D — The API contract: Python → OpenAPI → TypeScript](#part-d--the-api-contract-python--openapi--typescript) (steps 19–25)
- [Part E — Root glue: Makefile, pre-commit, editor](#part-e--root-glue-makefile-pre-commit-editor) (steps 26–28)
- [Part F — CI with GitHub Actions](#part-f--ci-with-github-actions) (step 29)
- [Part G — ADRs, README, PR, tag, template repo](#part-g--adrs-readme-pr-tag-template-repo) (steps 30–34)
- [Final checklist](#final-checklist)
- [Troubleshooting](#troubleshooting)
- [Concepts you met in M0](#concepts-you-met-in-m0)

---

## How this repo differs from the plan and from the template

You asked for a monorepo shaped like `../nextjs-fastapi-template`. That template has two sibling apps at the root (`fastapi_backend/`, `nextjs-frontend/`), each with its own package manager, plus shared glue at the root (`Makefile`, `.pre-commit-config.yaml`, `.github/workflows/`, `docker-compose.yml`). Folio uses the same shape.

| Folio plan says | This guide uses | Why |
| --- | --- | --- |
| `apps/api/` | `fastapi_backend/` | same as the template |
| `apps/web/` | `nextjs-frontend/` | same as the template |
| `infra/`, `docs/adr/` | `infra/` (from M4), `docs/adr/` (now) | unchanged |

What we **keep** from the template:

- Root `Makefile` as the single entry point (`make dev`, `make check`, …).
- A Python command, `commands/generate_openapi.py`, that writes `openapi.json` into the frontend folder, and a frontend script that generates a TypeScript client from that file. The schema is a **committed file**, so the frontend can be type-checked without a running API, and every API change shows up as a diff in your PR.
- Root `.pre-commit-config.yaml` with hooks for both apps, including one that regenerates the contract when Python changes.

What we **change** from the template:

| Template | Folio M0 | Reason |
| --- | --- | --- |
| Python 3.12 | Python 3.13 | the plan pins 3.13 |
| `@hey-api/openapi-ts` + axios | `openapi-typescript` + `openapi-fetch` | the plan's choice; types only, tiny runtime, native `fetch` |
| `fastapi-users` | nothing yet | you build auth yourself in M2 |
| `app/` is flat (`models.py`, `users.py`, …) | `app/core`, `app/api`, `app/modules/<domain>` | the plan's layered, domain-grouped layout |
| `ruff-pre-commit` repo hooks | local hooks that call `uv run ruff` | the hook uses the exact ruff version in `uv.lock`, so CI and the hook never disagree |
| `docker-compose.yml` with Postgres | no compose yet | Postgres arrives in M1 |
| `pytest-asyncio` | `anyio` pytest plugin | the plan's choice; ships with FastAPI already |
| `watcher.py` / `watcher.js` | `make openapi` + a pre-commit hook | simpler; the watcher is an optional stretch at the end of Part D |

---

## What you will have at the end

```text
folio/
├── .github/
│   └── workflows/
│       └── ci.yml                    # backend, frontend and contract jobs
├── .vscode/
│   └── settings.json                 # optional: points VS Code at the backend venv
├── docs/
│   ├── adr/
│   │   ├── 0000-template.md
│   │   ├── 0001-monorepo-layout.md
│   │   └── 0002-api-contract-via-committed-openapi.md
│   ├── milestones/
│   │   └── m0-instructions.md        # this file
│   └── plan.md                       # the Folio learning plan
├── fastapi_backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                   # create_app(), lifespan, CORS
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   ├── config.py             # Settings + cached get_settings()
│   │   │   └── logging.py
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   ├── deps.py               # SettingsDep
│   │   │   ├── health.py             # /healthz, /readyz
│   │   │   └── router.py             # aggregates all routers
│   │   └── modules/
│   │       └── __init__.py           # domain packages arrive in M1+
│   ├── commands/
│   │   ├── __init__.py
│   │   └── generate_openapi.py       # writes ../nextjs-frontend/openapi.json
│   ├── tests/
│   │   ├── __init__.py
│   │   ├── conftest.py
│   │   ├── test_cors.py
│   │   ├── test_health.py
│   │   └── test_settings.py
│   ├── .env.example
│   ├── .python-version
│   ├── pyproject.toml
│   └── uv.lock
├── nextjs-frontend/
│   ├── app/
│   │   ├── layout.tsx
│   │   ├── page.tsx                  # renders <ApiStatus />
│   │   └── globals.css
│   ├── components/
│   │   └── api-status.tsx            # client component calling /healthz
│   ├── lib/
│   │   └── api/
│   │       ├── client.ts             # openapi-fetch client
│   │       ├── schema.d.ts           # GENERATED from openapi.json
│   │       └── types.ts              # Schema<"HealthResponse"> helper
│   ├── openapi.json                  # GENERATED by the backend
│   ├── .env.example
│   ├── .nvmrc
│   ├── .prettierrc.json
│   ├── .prettierignore
│   ├── eslint.config.mjs
│   ├── next.config.ts
│   ├── package.json
│   ├── pnpm-lock.yaml
│   ├── pnpm-workspace.yaml
│   └── tsconfig.json
├── .gitignore
├── .pre-commit-config.yaml
├── Makefile
└── README.md
```

How the pieces connect:

```text
 Python (Pydantic models)                       TypeScript
 ────────────────────────                       ──────────
 app/api/health.py                              components/api-status.tsx
   class HealthResponse(BaseModel)                uses Schema<"HealthResponse">
            │                                                ▲
            │ make openapi (step 1)                          │ tsc / next build
            ▼                                                │
 nextjs-frontend/openapi.json ──── pnpm generate:api ───▶ lib/api/schema.d.ts
                                    (step 2)
```

Rename a field in the Pydantic model, run `make openapi`, and `tsc` fails wherever the frontend used the old name. That is the third "Done when" check.

---

## Part A — Prerequisites and repo setup

### Step 1 — Check your tools

Run each line and compare with the minimum version.

```bash
uv --version          # need 0.5+   (you have 0.11.x)
node --version        # need 20.9+  (Next.js 16 minimum; you have v24)
pnpm --version        # need 10+    (you have 12.x)
git --version         # any recent
gh --version          # GitHub CLI, for creating the repo and PR
docker --version      # not needed until M1, but good to confirm
```

If something is missing:

```bash
# uv (Astral's Python package and project manager)
curl -LsSf https://astral.sh/uv/install.sh | sh

# Node via nvm, then pnpm via corepack
nvm install 24 && nvm use 24
corepack enable && corepack prepare pnpm@latest --activate

# GitHub CLI
brew install gh && gh auth login
```

Install Python 3.13 **through uv** (uv manages its own interpreters, separate from pyenv or Homebrew):

```bash
uv python install 3.13
uv python list --only-installed     # you should see cpython-3.13.x
```

> **Node analogy:** `uv python install` is to Python what `nvm install` is to Node. You never activate a venv by hand: `uv run <cmd>` finds the project's `.venv` and runs inside it, like `pnpm exec`.

### Step 2 — Initialise the repo and move the plan into `docs/`

```bash
cd ~/Development/opensource-projects/folio
git init -b main

mkdir -p docs/adr docs/milestones
mv "Folio FastAPI + Next.js + Terraform Learning Project.md" docs/plan.md
mv m0-instructions.md docs/milestones/m0-instructions.md
```

Create the root `.gitignore`. It covers Python, secrets, OS files and (ahead of time) Terraform. The Next.js app adds its own `.gitignore` in step 15.

```gitignore
# --- OS / editors ---
.DS_Store
.idea/
.vscode/*
!.vscode/settings.json
!.vscode/extensions.json

# --- Python (fastapi_backend) ---
__pycache__/
*.py[cod]
.venv/
.pytest_cache/
.mypy_cache/
.ruff_cache/
.coverage
htmlcov/

# --- Secrets ---
.env
.env.*
!.env.example

# --- Node (nextjs-frontend has its own .gitignore too) ---
node_modules/

# --- Terraform (from M4) ---
.terraform/
*.tfstate
*.tfstate.*
*.tfplan
```

Create a one-line `README.md` for now (you write the real one in step 31):

```bash
echo "# Folio" > README.md
```

Make the first commit on `main`:

```bash
git add .
git commit -m "chore: initial commit with plan and M0 guide"
```

### Step 3 — Create the GitHub repo and the `m0` branch

```bash
# --private or --public, your choice
gh repo create folio --private --source=. --remote=origin --push
```

The plan's rule is one milestone = one branch = one PR:

```bash
git switch -c m0
```

Everything from here to step 32 happens on `m0`. Commit after each part; suggested messages are given at the end of each part.

---

## Part B — Backend: FastAPI with uv

All commands in Part B run from `fastapi_backend/` unless stated otherwise.

### Step 4 — Create the Python project

```bash
mkdir fastapi_backend && cd fastapi_backend

uv init --bare --vcs none --name folio-api --python 3.13
uv python pin 3.13
```

What those flags do:

| Flag | Meaning |
| --- | --- |
| `--bare` | create only `pyproject.toml`, without the sample `main.py`, `README.md` or `src/` folder |
| `--vcs none` | don't create a nested git repo; the monorepo root already has one |
| `--name folio-api` | the package name in `pyproject.toml` |
| `--python 3.13` | sets `requires-python = ">=3.13"` |
| `uv python pin 3.13` | writes `.python-version`, so `uv run` and CI always use 3.13 |

### Step 5 — Add dependencies

Runtime dependencies:

```bash
uv add "fastapi[standard]" pydantic-settings
```

- `fastapi[standard]` brings FastAPI plus the `fastapi` CLI, Uvicorn, httpx and `python-multipart`. It is what the FastAPI docs install.
- `pydantic-settings` reads configuration from environment variables and `.env` files into a typed class.

Development dependencies (go into `[dependency-groups].dev`, never shipped in the production image):

```bash
uv add --dev ruff mypy pytest httpx anyio pre-commit
```

| Package | Node equivalent | Role |
| --- | --- | --- |
| `ruff` | ESLint + Prettier | linter **and** formatter, written in Rust, very fast |
| `mypy` | `tsc --noEmit` | static type checker |
| `pytest` | Jest / Vitest | test runner |
| `httpx` | supertest | `AsyncClient` + `ASGITransport` calls the app in memory |
| `anyio` | — | its pytest plugin runs `async def` tests (it is already a FastAPI dependency; listing it pins it explicitly) |
| `pre-commit` | husky + lint-staged | git hooks |

`uv add` did three things: edited `pyproject.toml`, resolved and wrote `uv.lock`, and created `.venv/` with everything installed. Check:

```bash
uv run python --version          # Python 3.13.x
uv run fastapi --version
ls -a                            # .python-version  .venv  pyproject.toml  uv.lock
```

> `uv.lock` is your `pnpm-lock.yaml`. Commit it. `uv sync` installs exactly what it says; `uv sync --locked` (used in CI) fails if `pyproject.toml` and `uv.lock` disagree.

> **Point your editor at the venv now.** VS Code and Cursor don't look for `.venv` inside a subfolder, so imports like `pydantic_settings` show as "could not be resolved" (basedpyright / Pylance `reportMissingImports`) even though `uv run` works. Run `Cmd+Shift+P` → **Python: Select Interpreter** → **Enter interpreter path…** → `fastapi_backend/.venv/bin/python`, then do [step 28](#step-28--optional-vs-code-settings-for-a-monorepo) right away so the setting is saved for the repo.

### Step 6 — Configure ruff, mypy and pytest in `pyproject.toml`

Python tools read their config from `[tool.<name>]` sections in `pyproject.toml`, so there are no separate dotfiles. Open `pyproject.toml`. The top should already look like this (versions may be newer):

```toml
[project]
name = "folio-api"
version = "0.1.0"
requires-python = ">=3.13"
dependencies = [
    "fastapi[standard]>=0.165.2",
    "pydantic-settings>=2.16.4",
]

[dependency-groups]
dev = [
    "anyio>=4.16.0",
    "httpx>=0.29.0",
    "mypy>=2.4.1",
    "pre-commit>=4.7.0",
    "pytest>=9.2.0",
    "ruff>=0.17.6",
]
```

Append the following below it:

```toml
[tool.uv]
package = false

[tool.ruff]
line-length = 100
target-version = "py313"

[tool.ruff.lint]
select = [
    "E", "W",   # pycodestyle
    "F",        # pyflakes
    "I",        # isort (import order)
    "B",        # flake8-bugbear
    "UP",       # pyupgrade
    "N",        # pep8-naming
    "SIM",      # flake8-simplify
    "C4",       # flake8-comprehensions
    "ASYNC",    # flake8-async: blocking calls inside async def
    "PT",       # flake8-pytest-style
    "FAST",     # FastAPI-specific rules
    "RUF",      # ruff-specific rules
]

[tool.ruff.lint.isort]
known-first-party = ["app", "commands"]

[tool.mypy]
python_version = "3.13"
strict = true
files = ["app"]
plugins = ["pydantic.mypy"]

[tool.pydantic-mypy]
init_forbid_extra = true
init_typed = true
warn_required_dynamic_aliases = true

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
addopts = "-ra --strict-markers --strict-config"
markers = ["slow: tests that take more than a second (deselect with -m 'not slow')"]
```

Why each setting:

- `**[tool.uv] package = false**`: Folio is an application, not a library you publish. uv won't try to build or install it as a package; `app` is imported straight from the folder.
- **ruff** `select`: ruff enables only `E` and `F` by default. This list adds rules that catch real bugs. Two matter for this course:
  - `ASYNC` flags blocking calls such as `time.sleep()` inside `async def`. That is the exact mistake the M1 async lab is about.
  - `FAST` holds FastAPI-specific rules: use `Annotated` for dependencies (`FAST002`), and don't repeat `response_model=` when the return annotation already says it (`FAST001`).
- `**known-first-party**`: tells the import sorter that `app` and `commands` are your code, so they sort into their own block after third-party imports.
- **mypy** `strict = true` **on** `app/`: the plan asks for strict mode on `app/`. Strict means every function needs type hints, no implicit `Any`, and no untyped calls. Tests stay unchecked to keep them quick to write.
- `**pydantic.mypy` plugin**: teaches mypy how Pydantic builds `__init__` from fields. Without it, `Settings(app_name=1)` would not be flagged.
- **pytest** `pythonpath = ["."]`: puts `fastapi_backend/` on `sys.path`, so `from app.main import create_app` works in tests.
- `**--strict-markers --strict-config**`: a typo in a marker name or a config key becomes an error rather than being silently ignored.

Sync once more (adding config sections changes nothing in the lockfile, but this confirms the file still parses):

```bash
uv sync
```

### Step 7 — Create the folder structure

```bash
mkdir -p app/core app/api app/modules commands tests
touch app/__init__.py app/core/__init__.py app/api/__init__.py app/modules/__init__.py \
      commands/__init__.py tests/__init__.py
```

The layer rules from the plan, in practice:

| Folder | Holds | Rule |
| --- | --- | --- |
| `app/core/` | settings, logging; later the DB engine, security helpers, Redis | no FastAPI routes |
| `app/api/` | router aggregation, shared dependencies, health checks | HTTP only |
| `app/modules/<domain>/` | `router.py`, `service.py`, `repository.py`, `schemas.py`, `models.py` per domain | added from M1 (`tenants`, `auth`, …) |
| `commands/` | CLI scripts run with `python -m commands.<name>` | may import `app` |
| `tests/` | pytest suite | mirrors `app/` as it grows |

Empty `__init__.py` files turn folders into importable packages. Python 3 can import folders without them (namespace packages), but mypy, pytest and ruff all behave more predictably with them.

### Step 8 — Settings: `app/core/config.py`

```python
"""Application settings, read from environment variables and an optional .env file."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Folio API"
    app_version: str = "0.1.0"
    environment: Literal["local", "test", "dev", "prod"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Origins allowed to call the API from a browser. Read from env as JSON:
    # CORS_ORIGINS='["http://localhost:3000"]'
    cors_origins: list[str] = ["http://localhost:3000"]

    # Set to an empty string to hide /docs, /redoc and /openapi.json.
    openapi_url: str = "/openapi.json"


@lru_cache
def get_settings() -> Settings:
    """Build Settings once per process; every later call returns the cached object."""
    return Settings()
```

How it works:

- **Lookup order** for each field: an explicit keyword argument, then an environment variable, then the `.env` file, then the default. Matching is case-insensitive: the field `app_name` reads `APP_NAME`.
- `**Literal[...]**` validates at startup. `ENVIRONMENT=staging` crashes the app immediately with a clear error instead of misbehaving later. This is the Zod-for-env pattern.
- `**list[str]` from an env var** must be JSON: `CORS_ORIGINS=["http://localhost:3000"]`. pydantic-settings parses complex types as JSON.
- `**extra="ignore"**`: unknown keys in `.env` don't crash the app. That helps when the file is shared with other tools.
- **Every field has a default**, so the app (and CI) starts with no `.env` at all. Secrets such as `JWT_SECRET` in M2 will have **no** default, so a missing secret fails fast.
- `**@lru_cache**` makes `get_settings()` a lazy singleton: the first call reads env and `.env`, later calls return the same object. In tests you can reset it with `get_settings.cache_clear()`.

> Why a function and not a module-level `settings = Settings()` as in the template? A module-level object is built at import time, so tests can't change env vars before it exists. A function lets you build it on demand and swap it with `dependency_overrides` (step 13).

Create `fastapi_backend/.env.example` (committed; documents every key):

```dotenv
# Copy to .env and adjust. Every key is optional: Settings has defaults.
APP_NAME="Folio API"
ENVIRONMENT=local
LOG_LEVEL=INFO
CORS_ORIGINS=["http://localhost:3000"]
OPENAPI_URL=/openapi.json
```

Then make your local copy (ignored by git):

```bash
cp .env.example .env
```

**Checkpoint:**

```bash
uv run python -c "from app.core.config import get_settings; print(get_settings())"
# app_name='Folio API' app_version='0.1.0' environment='local' log_level='INFO' cors_origins=['http://localhost:3000'] openapi_url='/openapi.json'

ENVIRONMENT=staging uv run python -c "from app.core.config import Settings; Settings()"
# pydantic_core._pydantic_core.ValidationError: 1 validation error for Settings
# environment
#   Input should be 'local', 'test', 'dev' or 'prod' ...
```

### Step 9 — Logging: `app/core/logging.py`

```python
"""Plain stdlib logging for now. M12 replaces this with structlog JSON logs."""

import logging


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    )
```

`basicConfig` configures the root logger once (later calls do nothing). Uvicorn configures only its own `uvicorn.*` loggers, so the two don't clash. Each module gets its own logger with `logging.getLogger("folio")` or `logging.getLogger(__name__)`.

### Step 10 — Shared dependencies: `app/api/deps.py`

```python
"""Reusable FastAPI dependencies, exposed as Annotated aliases."""

from typing import Annotated

from fastapi import Depends

from app.core.config import Settings, get_settings

SettingsDep = Annotated[Settings, Depends(get_settings)]
```

`Annotated[Settings, Depends(get_settings)]` tells FastAPI: "this parameter is a `Settings`; to get one, call `get_settings()`." Naming it `SettingsDep` means routes just write `settings: SettingsDep`. In M1 you add `SessionDep` here, and in M2 `CurrentUserDep`, the same way.

> **NestJS analogy:** `Depends` is constructor injection without a container. FastAPI resolves the dependency graph per request, caches each dependency within that request, and lets you swap any of them with `app.dependency_overrides[original] = replacement`.

### Step 11 — Health routes: `app/api/health.py`

```python
"""Liveness and readiness probes."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import SettingsDep

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, str]


@router.get("/healthz")
async def healthz(settings: SettingsDep) -> HealthResponse:
    """Liveness: 200 while the process can serve HTTP. Checks nothing external."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
    )


@router.get("/readyz")
async def readyz() -> ReadinessResponse:
    """Readiness: stub until M1 (Postgres) and M5 (Redis) add real checks."""
    return ReadinessResponse(status="ready", checks={})
```

Things to notice:

- **Liveness vs readiness.** `/healthz` answers "is the process alive?" and must never touch the database. If it did, a database blip would make ECS restart every API container (M9, M10). `/readyz` answers "can I take traffic right now?" and will check Postgres and Redis.
- **The return annotation is the response model.** FastAPI reads `-> HealthResponse` to validate the output, filter extra fields and document it in OpenAPI. Writing `response_model=HealthResponse` as well is redundant, and ruff's `FAST001` will flag it.
- `**Literal["ok"]**` becomes `status: "ok"` in TypeScript, not just `string`. The frontend gets an exact type.
- **The docstring** becomes the endpoint description in `/docs`.
- `**async def` vs `def`.** These handlers do no blocking I/O, so `async def` runs them directly on the event loop. A plain `def` would be sent to the threadpool, which is pointless overhead here. You will measure the difference in M1's async lab.

### Step 12 — Router aggregation: `app/api/router.py`

```python
"""Aggregates every router in the app. main.py includes only this one."""

from fastapi import APIRouter

from app.api import health

api_router = APIRouter()
api_router.include_router(health.router)
```

From M1 on, each domain router is added here, for example `api_router.include_router(tenants.router, prefix="/tenants")`. `main.py` never changes when a domain is added.

### Step 13 — The app factory and lifespan: `app/main.py`

```python
"""Application factory and ASGI entry point."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging

logger = logging.getLogger("folio")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    # Everything before `yield` runs once at startup (M1: DB engine, M6: embedding model).
    logger.info(
        "startup: %s %s (%s)", settings.app_name, settings.app_version, settings.environment
    )
    yield
    # Everything after `yield` runs once at shutdown (M1: engine.dispose()).
    logger.info("shutdown: %s", settings.app_name)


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
    app.dependency_overrides[get_settings] = lambda: settings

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

Line by line:

- `**lifespan**` replaces the deprecated `@app.on_event("startup")` and `("shutdown")`. It is one async context manager: code before `yield` is startup, code after is shutdown. Anything you create before `yield` (a DB engine, a model) is guaranteed to be cleaned up after it. M1, M6 and M9 fill this in.
- `**create_app(settings=None)**`: a factory, so tests can build a fresh app with custom settings and no shared state between tests.
- `**app.state.settings**`: a place to hang process-wide objects. The lifespan reads settings from here.
- `**app.dependency_overrides[get_settings] = lambda: settings**` ties things together. Without it, `create_app(test_settings)` would configure CORS with `test_settings`, while routes using `SettingsDep` would still call the global `get_settings()` and see different values.
- `**openapi_url=settings.openapi_url or None**`: `OPENAPI_URL=""` turns into `None`, which disables `/openapi.json`, `/docs` and `/redoc`. You might do that in prod.
- `**CORSMiddleware**`:
  - `allow_origins=["http://localhost:3000"]` is an exact allow-list. Never use `["*"]` together with `allow_credentials=True`; browsers reject that combination anyway.
  - `allow_credentials=True` is needed in M2 for the refresh-token cookie.
  - `allow_methods` and `allow_headers` are wide open for now; M3 narrows them.
- `**app = create_app()` at module level**: the `fastapi` CLI and Uvicorn need an importable `app` object. Tests ignore it and call `create_app()` themselves.

### Step 14 — Run, lint, type-check and test the backend

**14a. Run it.**

```bash
uv run fastapi dev app/main.py
```

You should see, among Uvicorn's lines:

```text
INFO     folio: startup: Folio API 0.1.0 (local)
```

In a second terminal:

```bash
curl -s localhost:8000/healthz
# {"status":"ok","service":"Folio API","version":"0.1.0","environment":"local"}

curl -s localhost:8000/readyz
# {"status":"ready","checks":{}}
```

Open http://localhost:8000/docs and try both endpoints from Swagger UI. Open http://localhost:8000/openapi.json: this JSON is what the frontend types will be generated from.

Press `Ctrl-C` in the server terminal and watch for `folio: shutdown: Folio API`. That proves the code after `yield` runs.

> `fastapi dev` = Uvicorn with `--reload`, bound to 127.0.0.1. `fastapi run` (used in M9's Docker image) = no reload, bound to 0.0.0.0.

**14b. Lint and format.**

```bash
uv run ruff check .          # lint
uv run ruff format --check . # would formatting change anything?
uv run ruff format .         # apply formatting
uv run ruff check --fix .    # apply safe autofixes (e.g. import order)
```

**Try on purpose (2 min).** Create `app/_scratch.py`:

```python
import time


async def handler() -> None:
    time.sleep(1)
```

Run `uv run ruff check app/_scratch.py`. You get `ASYNC251 Async functions should not call time.sleep`. Now add `response_model=HealthResponse` back to `@router.get("/healthz")` and you get `FAST001`. Delete the scratch file and undo the change.

**14c. Type-check.**

```bash
uv run mypy
# Success: no issues found in 10 source files
```

**Try on purpose:** in `healthz`, change `version=settings.app_version` to `version=1`. mypy (with the Pydantic plugin) reports `Argument "version" to "HealthResponse" has incompatible type "int"; expected "str"`. Undo it.

**14d. Tests.** Create the four files below.

`tests/conftest.py` holds shared fixtures, the pytest version of `beforeEach`:

```python
from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def anyio_backend() -> str:
    """Run async tests on asyncio only (anyio would otherwise also try trio)."""
    return "asyncio"


@pytest.fixture
def settings() -> Settings:
    # _env_file=None: ignore your local .env so tests behave the same on every machine.
    return Settings(_env_file=None, environment="test")


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
```

How the fixtures fit together:

- pytest injects fixtures **by parameter name**. `client` asks for `app`, which asks for `settings`. A test that asks for `client` gets the whole chain built for it, fresh for each test.
- `**ASGITransport**` calls the ASGI app in memory, with no network or port. It's the supertest of FastAPI.
- `**ASGITransport` does not run the lifespan.** That's fine today because the lifespan only logs. In M2, when the lifespan creates the DB engine, you will wrap the app in `asgi_lifespan.LifespanManager`, as the plan says.
- `**yield` in a fixture**: code after `yield` is teardown (`afterEach`). Here the `async with` closes the client.

`tests/test_health.py`:

```python
import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.anyio


async def test_healthz_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/healthz")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["environment"] == "test"


async def test_readyz_is_a_stub_that_reports_ready(client: AsyncClient) -> None:
    response = await client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {}}


async def test_openapi_schema_lists_health_routes(client: AsyncClient) -> None:
    response = await client.get("/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/healthz" in paths
    assert "/readyz" in paths
```

`pytestmark = pytest.mark.anyio` marks every test in the file as async-capable. The anyio plugin then runs them, and their async fixtures, on the event loop chosen by `anyio_backend`.

`tests/test_cors.py` turns the "Try on purpose" CORS lesson into a permanent test:

```python
import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.anyio

ALLOWED = "http://localhost:3000"
BLOCKED = "http://evil.example"


async def test_allowed_origin_gets_cors_header(client: AsyncClient) -> None:
    response = await client.get("/healthz", headers={"Origin": ALLOWED})

    assert response.headers["access-control-allow-origin"] == ALLOWED


async def test_other_origin_still_gets_a_response_but_no_cors_header(client: AsyncClient) -> None:
    response = await client.get("/healthz", headers={"Origin": BLOCKED})

    # The server answers normally: CORS is not access control.
    assert response.status_code == 200
    # It just doesn't grant permission, so a *browser* would hide the body from the page.
    assert "access-control-allow-origin" not in response.headers


async def test_preflight_from_other_origin_is_rejected(client: AsyncClient) -> None:
    response = await client.options(
        "/healthz",
        headers={"Origin": BLOCKED, "Access-Control-Request-Method": "GET"},
    )

    assert response.status_code == 400
```

`tests/test_settings.py`:

```python
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, get_settings
from app.main import create_app


def test_env_vars_override_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_NAME", "Folio Test")
    monkeypatch.setenv("CORS_ORIGINS", '["https://app.example.com"]')

    settings = Settings(_env_file=None)

    assert settings.app_name == "Folio Test"
    assert settings.cors_origins == ["https://app.example.com"]


def test_invalid_environment_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "staging")

    with pytest.raises(ValueError, match="environment"):
        Settings(_env_file=None)


def test_get_settings_is_cached() -> None:
    assert get_settings() is get_settings()


@pytest.mark.anyio
async def test_dependency_override_replaces_settings() -> None:
    app = create_app(Settings(_env_file=None, environment="test"))
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, app_name="Overridden"
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        response = await client.get("/healthz")

    assert response.json()["service"] == "Overridden"
```

- `monkeypatch.setenv` sets an env var for one test and restores it afterwards (like `vi.stubEnv`).
- The last test is your first use of `dependency_overrides`, the tool you will use in M7 to swap the real LLM for `FakeLLM`.
- Pydantic's `ValidationError` subclasses `ValueError`, so `pytest.raises(ValueError, ...)` catches it.

Run the suite:

```bash
uv run pytest -v
```

Expected: **10 passed**. Useful flags: `-x` stops at the first failure, `-k cors` runs only tests whose name contains "cors", and `--lf` reruns only the last failures.

**Commit Part B:**

```bash
cd ..   # back to repo root
git add fastapi_backend
git status   # confirm .env and .venv are NOT listed
git commit -m "feat(api): FastAPI skeleton with settings, lifespan, CORS, health checks and tests"
```

---

## Part C — Frontend: Next.js 16 with pnpm

All commands in Part C run from `nextjs-frontend/` unless stated otherwise.

### Step 15 — Scaffold the Next.js app

From the **repo root**:

```bash
pnpm create next-app@latest nextjs-frontend \
  --ts --eslint --tailwind --app --no-src-dir \
  --import-alias "@/*" --use-pnpm --disable-git --no-agent-feedback
```

If it still asks questions (for example about the React Compiler or Turbopack), accept the defaults.

| Flag | Meaning |
| --- | --- |
| `--ts` | TypeScript |
| `--eslint` | ESLint 9+/10 flat config (`eslint.config.mjs`) |
| `--tailwind` | Tailwind CSS v4 |
| `--app` | App Router (not Pages Router) |
| `--no-src-dir` | `app/` sits at the project root, like the template |
| `--import-alias "@/*"` | `import x from "@/lib/..."` instead of `../../lib/...` |
| `--use-pnpm` | creates `pnpm-lock.yaml` and sets `packageManager` in `package.json` |
| `--disable-git` | no nested git repo; the monorepo root already has one |

Look at what you got:

```bash
cd nextjs-frontend
ls -a
cat package.json
```

Notes on generated files:

- `**package.json` → `"packageManager": "pnpm@x.y.z"**`: pins pnpm. CI reads this field (step 29).
- `**pnpm-workspace.yaml**` contains an `allowBuilds:` list (for example `sharp`, `unrs-resolver`). Recent pnpm versions don't run dependency install scripts unless approved. If pnpm ever warns about "ignored build scripts", run `pnpm approve-builds`.
- `**next.config.ts**` may contain `cacheComponents: true` and Turbopack settings, depending on the current defaults. Leave them as they are.
- `**AGENTS.md**` holds hints for coding agents about current Next.js APIs. Keep it or delete it.
- `**.gitignore**` contains `.env*`, which would also hide `.env.example`. Fix that now by adding this to the end of `nextjs-frontend/.gitignore`:
  ```gitignore

  # Keep the example env file in git
  !.env.example
  ```
- You may see `✗ unmet peer eslint` from `eslint-plugin-import` (pulled in by `eslint-config-next`). It comes from upstream and is harmless; lint still runs.

Pin the Node version for yourself and for CI:

```bash
echo "24" > .nvmrc
```

**Checkpoint:**

```bash
pnpm dev
```

Open http://localhost:3000. You should see the default Next.js page. Stop it with `Ctrl-C`.

### Step 16 — Add the API client and Prettier

```bash
pnpm add openapi-fetch
pnpm add -D openapi-typescript prettier eslint-config-prettier
```

| Package | Role |
| --- | --- |
| `openapi-typescript` | dev tool: turns `openapi.json` into a `.d.ts` file of types (`paths`, `components`) |
| `openapi-fetch` | about 6 kB runtime: a `fetch` wrapper typed by those `paths`, so `api.GET("/healthz")` knows the response shape |
| `prettier` | formatter (the template uses it too) |
| `eslint-config-prettier` | turns off ESLint style rules that would fight Prettier |

### Step 17 — Scripts, Prettier and ESLint config

Add scripts. You can edit `package.json` by hand, or run:

```bash
npm pkg set \
  scripts.lint="eslint --max-warnings=0" \
  scripts.typecheck="next typegen && tsc --noEmit" \
  scripts.format="prettier --write ." \
  scripts.format:check="prettier --check ." \
  scripts.generate:api="openapi-typescript ./openapi.json -o ./lib/api/schema.d.ts"
```

The `scripts` block should now be:

```json
"scripts": {
  "dev": "next dev",
  "build": "next build",
  "start": "next start",
  "lint": "eslint --max-warnings=0",
  "typecheck": "next typegen && tsc --noEmit",
  "format": "prettier --write .",
  "format:check": "prettier --check .",
  "generate:api": "openapi-typescript ./openapi.json -o ./lib/api/schema.d.ts"
}
```

- `lint --max-warnings=0` makes warnings fail CI too.
- `next typegen` generates `next-env.d.ts` and route types (both gitignored) **before** `tsc` runs, so a fresh CI checkout type-checks cleanly without running `next dev` first.

Create `nextjs-frontend/.prettierrc.json`:

```json
{
  "printWidth": 100
}
```

Create `nextjs-frontend/.prettierignore`:

```gitignore
.next
node_modules
pnpm-lock.yaml
# Generated files: their generators own the formatting.
openapi.json
lib/api/schema.d.ts
```

Replace `nextjs-frontend/eslint.config.mjs` with:

```js
import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";
import prettier from "eslint-config-prettier/flat";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  // Must come last: turns off ESLint rules that would fight Prettier's formatting.
  prettier,
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
    // Generated from the API's OpenAPI schema; never edit by hand:
    "lib/api/schema.d.ts",
  ]),
]);

export default eslintConfig;
```

### Step 18 — Environment variables

Create `nextjs-frontend/.env.example`:

```dotenv
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
```

Then:

```bash
cp .env.example .env.local
```

- Only variables prefixed `NEXT_PUBLIC_` reach browser code. Next.js **inlines** them into the JavaScript bundle at build time, so they are not secret and are not read at runtime. Changing `.env.local` needs a `pnpm dev` restart.
- The browser needs this URL because `ApiStatus` (step 23) calls the API **from the browser**. That's deliberate: CORS only exists in browsers, and the M0 experiment needs a browser request.

**Commit Part C:**

```bash
cd ..
git add nextjs-frontend
git status   # .env.local and node_modules must NOT be listed; .env.example must be
git commit -m "feat(web): scaffold Next.js 16 app with prettier, eslint and openapi tooling"
```

---

## Part D — The API contract: Python → OpenAPI → TypeScript

### Step 19 — The export command: `fastapi_backend/commands/generate_openapi.py`

```python
"""Write the API's OpenAPI schema to a file so the frontend can generate types from it.

Usage (from fastapi_backend/):
    uv run python -m commands.generate_openapi
    uv run python -m commands.generate_openapi --output ../nextjs-frontend/openapi.json
"""

import argparse
import json
from pathlib import Path

from app.main import create_app

DEFAULT_OUTPUT = Path(__file__).resolve().parents[2] / "nextjs-frontend" / "openapi.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    schema = create_app().openapi()
    output: Path = args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    print(f"OpenAPI schema written to {output}")


if __name__ == "__main__":
    main()
```

- `app.openapi()` builds the schema in process, with no running server. That's why CI can do it.
- `parents[2]` walks up from `commands/generate_openapi.py` to `commands/`, then `fastapi_backend/`, then the repo root. The default path works wherever you run it from.
- The trailing `"\n"` keeps the `end-of-file-fixer` pre-commit hook from rewriting the file on every commit.
- `python -m commands.generate_openapi` (module mode) puts the current directory on `sys.path`, so `from app.main import ...` resolves. Always run it from `fastapi_backend/`.

Run it:

```bash
cd fastapi_backend
uv run python -m commands.generate_openapi
# OpenAPI schema written to .../folio/nextjs-frontend/openapi.json
head -20 ../nextjs-frontend/openapi.json
```

### Step 20 — Generate TypeScript types

```bash
cd ../nextjs-frontend
pnpm generate:api
# ✨ openapi-typescript 7.x
# 🚀 ./openapi.json → ./lib/api/schema.d.ts
```

Open `lib/api/schema.d.ts` and find:

```ts
HealthResponse: {
    /**
     * Status
     * @constant
     */
    status: "ok";
    /** Service */
    service: string;
    /** Version */
    version: string;
    /** Environment */
    environment: string;
};
```

That's your Pydantic model, now a TypeScript type. The file also exports `paths`, which maps every URL and method to its parameters and responses.

### Step 21 — The typed client: `lib/api/client.ts`

```bash
mkdir -p lib/api components
```

`nextjs-frontend/lib/api/client.ts`:

```ts
import createClient from "openapi-fetch";

import type { paths } from "./schema";

/**
 * Typed client for the Folio API.
 *
 * `paths` is generated from FastAPI's OpenAPI schema (`pnpm generate:api`),
 * so every URL, parameter and response body here is checked by TypeScript.
 */
export const api = createClient<paths>({
  baseUrl: process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000",
});
```

`nextjs-frontend/lib/api/types.ts` (a shorthand so components don't spell out `components["schemas"][...]`):

```ts
import type { components } from "./schema";

/** Shorthand for a schema (Pydantic model) defined by the API. */
export type Schema<Name extends keyof components["schemas"]> = components["schemas"][Name];
```

Try the types in your editor: type `api.GET("/` and autocomplete offers `/healthz` and `/readyz`. Type `api.GET("/nope")` and you get a red squiggle.

### Step 22 — The status component: `components/api-status.tsx`

```tsx
"use client";

import { useEffect, useState } from "react";

import { api } from "@/lib/api/client";
import type { Schema } from "@/lib/api/types";

type Status =
  | { kind: "loading" }
  | { kind: "healthy"; health: Schema<"HealthResponse"> }
  | { kind: "down"; reason: string };

export function ApiStatus() {
  const [status, setStatus] = useState<Status>({ kind: "loading" });

  useEffect(() => {
    const controller = new AbortController();

    api
      .GET("/healthz", { signal: controller.signal })
      .then(({ data, response }) => {
        if (data?.status === "ok") {
          setStatus({ kind: "healthy", health: data });
        } else {
          setStatus({ kind: "down", reason: `HTTP ${response.status}` });
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        // A CORS rejection lands here as a TypeError ("Failed to fetch"):
        // the browser hides the response from us, so there is no status code.
        const reason = error instanceof Error ? error.message : "Network error";
        setStatus({ kind: "down", reason });
      });

    return () => controller.abort();
  }, []);

  if (status.kind === "loading") {
    return <p className="text-zinc-500">Checking API…</p>;
  }

  if (status.kind === "down") {
    return (
      <p className="font-medium text-red-600" role="alert">
        API unreachable: {status.reason}
      </p>
    );
  }

  const { health } = status;
  return (
    <div className="space-y-1">
      <p className="font-medium text-green-600">API healthy</p>
      <p className="text-sm text-zinc-500">
        {health.service} v{health.version} · {health.environment}
      </p>
    </div>
  );
}
```

- `**"use client"**`: in the App Router, components are Server Components by default and run only on the server. This one needs `useEffect` and must run in the browser, so it opts in.
- `**openapi-fetch` returns `{ data, error, response }**` and never throws for HTTP errors. It throws only for network failures, and a CORS block is one of those.
- `**data?.status === "ok"**`: `data.status` is typed as `"ok"`. That comparison is the line that will break when you rename the field in step 25.
- `**AbortController` and the cleanup function**: in dev, React Strict Mode mounts, unmounts and remounts every component to surface missing cleanup. The first request is aborted, and the `aborted` check stops it from showing a false error.
- **A discriminated union for state** (`kind: ...`) makes impossible states impossible: you can't have `health` while loading.

### Step 23 — The page: `app/page.tsx`

Replace the generated `nextjs-frontend/app/page.tsx` entirely:

```tsx
import { ApiStatus } from "@/components/api-status";

export default function Home() {
  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col justify-center gap-6 p-8">
      <h1 className="text-3xl font-semibold tracking-tight">Folio</h1>
      <p className="text-zinc-600">Chat with your documents.</p>
      <section className="rounded-lg border border-zinc-200 p-4">
        <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-zinc-500">
          Backend status
        </h2>
        <ApiStatus />
      </section>
    </main>
  );
}
```

`page.tsx` stays a Server Component and renders the client component inside it. That's the normal App Router pattern: keep the client part as small as possible.

Optionally, set `title: "Folio"` in the `metadata` export of `app/layout.tsx`.

Format, then run every frontend check:

```bash
pnpm format
pnpm lint
pnpm format:check
pnpm typecheck
pnpm build
```

All five must pass. `pnpm build` ends with a route table showing `○ /`.

### Step 24 — First "Done when": see "API healthy"

Two terminals:

```bash
# terminal 1
cd fastapi_backend && uv run fastapi dev app/main.py

# terminal 2
cd nextjs-frontend && pnpm dev
```

Open http://localhost:3000. You should see **"API healthy"** and `Folio API v0.1.0 · local` underneath.

Open DevTools → Network, reload, and click the `healthz` request. In the response headers you'll see `access-control-allow-origin: http://localhost:3000`. That header is the server granting the page permission to read the response.

#### Try on purpose: CORS is enforced by browsers, not servers

1. Stop the API. In `fastapi_backend/.env`, change the origin to a port you don't use:
   ```dotenv
     CORS_ORIGINS=["http://localhost:3001"]
   ```
2. Restart the API and reload http://localhost:3000. The page shows **"API unreachable: Failed to fetch"**. The DevTools console says something like:
   ```text
     Access to fetch at 'http://localhost:8000/healthz' from origin 'http://localhost:3000'
     has been blocked by CORS policy: No 'Access-Control-Allow-Origin' header is present...
   ```
3. Look at the Network tab: the request **was sent** and the server **returned 200**. Check the API logs too: `GET /healthz 200`. The browser received the response and refused to hand it to your JavaScript.
4. Now use curl, which ignores CORS:
   ```bash
     curl -i -H "Origin: http://localhost:3000" http://localhost:8000/healthz
   ```

     You get `200` and the full JSON body, just without an `access-control-allow-origin` header. curl doesn't care.
5. **Conclusion for your notes:** CORS protects *users' browsers* from pages on other sites reading responses with the user's cookies. It does **not** protect your API from scripts, curl or other servers. Authentication (M2) and authorisation (M3) do that.
6. Restore `CORS_ORIGINS=["http://localhost:3000"]` and restart. The page shows "API healthy" again. Your `tests/test_cors.py` encodes exactly this behaviour.

> Why no preflight `OPTIONS` request in the Network tab? A `GET` with no custom headers is a "simple request", so the browser sends it directly. In M2, `Authorization: Bearer ...` makes every call non-simple, and you will see an `OPTIONS` preflight before each one.

### Step 25 — Third "Done when": renaming a field breaks the TypeScript build

1. In `fastapi_backend/app/api/health.py`, rename the field `status` → `state` in `HealthResponse`, and `status="ok"` → `state="ok"` in `healthz()`.
2. Regenerate the contract (from the repo root):
   ```bash
     (cd fastapi_backend && uv run python -m commands.generate_openapi)
     (cd nextjs-frontend && pnpm generate:api && pnpm typecheck)
   ```
3. `tsc` fails:
   ```text
     components/api-status.tsx(22,19): error TS2339: Property 'status' does not exist on type
     '{ state: "ok"; service: string; version: string; environment: string; }'.
   ```

     `pnpm build` fails the same way.
4. Run `git diff nextjs-frontend/openapi.json`. The API change is visible as a reviewable diff. That's the point of committing the schema.
5. Revert the rename (`git checkout fastapi_backend/app/api/health.py`), regenerate both files again, and confirm `pnpm typecheck` passes.

> And if you forget to regenerate? The `contract` job in CI (step 29) regenerates both files and fails if they differ from what you committed. The pre-commit hook (step 27) normally regenerates them for you on commit.

#### Optional stretch: auto-regenerate on save

The template runs a `watcher.py` beside the dev server that regenerates on every save. If you want that, add `watchfiles` (already installed with `fastapi[standard]`) and run this in a third terminal from the repo root:

```bash
cd fastapi_backend && uv run watchfiles --filter python --target-type command "make -C .. openapi" app
```

Most of the time `make openapi`, or the pre-commit hook, is enough.

**Commit Part D:**

```bash
git add fastapi_backend/commands nextjs-frontend
git commit -m "feat: typed API contract from FastAPI OpenAPI to openapi-fetch; status page"
```

---

## Part E — Root glue: Makefile, pre-commit, editor

### Step 26 — Root `Makefile`

Create `Makefile` at the repo root. **Recipe lines must be indented with a real TAB, not spaces**, or make reports `missing separator`.

```makefile
# Folio monorepo task runner. Run `make` or `make help` to list targets.

BACKEND_DIR  := fastapi_backend
FRONTEND_DIR := nextjs-frontend

.DEFAULT_GOAL := help

.PHONY: help
help: ## List available targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

# ---------- setup ----------
.PHONY: install install-backend install-frontend install-hooks
install: install-backend install-frontend install-hooks ## Install everything (deps + git hooks)

install-backend: ## Create the Python venv and install backend deps
	cd $(BACKEND_DIR) && uv sync

install-frontend: ## Install frontend deps
	cd $(FRONTEND_DIR) && pnpm install

install-hooks: ## Install the pre-commit git hook
	cd $(BACKEND_DIR) && uv run pre-commit install

# ---------- dev servers ----------
.PHONY: dev dev-backend dev-frontend
dev: ## Run API and web together (Ctrl-C stops both)
	$(MAKE) -j2 dev-backend dev-frontend

dev-backend: ## Run the API with auto-reload on http://localhost:8000
	cd $(BACKEND_DIR) && uv run fastapi dev app/main.py

dev-frontend: ## Run Next.js on http://localhost:3000
	cd $(FRONTEND_DIR) && pnpm dev

# ---------- API contract ----------
.PHONY: openapi
openapi: ## Export openapi.json from FastAPI and regenerate TS types
	cd $(BACKEND_DIR) && uv run python -m commands.generate_openapi
	cd $(FRONTEND_DIR) && pnpm generate:api

# ---------- quality ----------
.PHONY: lint lint-backend lint-frontend format typecheck test check
lint: lint-backend lint-frontend ## Lint both apps

lint-backend:
	cd $(BACKEND_DIR) && uv run ruff check . && uv run ruff format --check .

lint-frontend:
	cd $(FRONTEND_DIR) && pnpm lint && pnpm format:check

format: ## Auto-format both apps
	cd $(BACKEND_DIR) && uv run ruff check --fix . && uv run ruff format .
	cd $(FRONTEND_DIR) && pnpm format

typecheck: ## mypy (strict) + tsc
	cd $(BACKEND_DIR) && uv run mypy
	cd $(FRONTEND_DIR) && pnpm typecheck

test: ## Run backend tests
	cd $(BACKEND_DIR) && uv run pytest

check: lint typecheck test ## Everything CI runs, locally
```

Notes:

- Each recipe line runs in its **own shell**, which is why every line starts with `cd ... &&`.
- `$$1` is a literal `$1` for awk; make eats a single `$`.
- `make dev` runs both servers in parallel (`-j2`); `Ctrl-C` stops both. Logs are interleaved; use two terminals with `make dev-backend` and `make dev-frontend` if you prefer.
- Targets with `## comment` appear in `make help`.

Try it:

```bash
make            # prints help
make check      # lint + typecheck + test, both apps
make openapi
make dev        # open http://localhost:3000 → "API healthy"
```

### Step 27 — pre-commit hooks: `.pre-commit-config.yaml`

Create it at the repo root:

```yaml
# Runs on `git commit`. Run on every file with: cd fastapi_backend && uv run pre-commit run --all-files
# Local hooks call the same tool versions as uv.lock / pnpm-lock.yaml, so the hook and CI never disagree.
fail_fast: false

repos:
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v6.0.0
    hooks:
      - id: trailing-whitespace
      - id: end-of-file-fixer
      - id: check-yaml
        args: ["--allow-multiple-documents"] # pnpm-lock.yaml is multi-document
      - id: check-toml
      - id: check-merge-conflict
      - id: check-added-large-files
        args: ["--maxkb=500"]
      - id: detect-private-key

  - repo: local
    hooks:
      # ---------- backend ----------
      - id: ruff-check
        name: ruff check (backend)
        entry: uv run --directory fastapi_backend ruff check --fix .
        language: system
        files: ^fastapi_backend/.*\.py$
        pass_filenames: false

      - id: ruff-format
        name: ruff format (backend)
        entry: uv run --directory fastapi_backend ruff format .
        language: system
        files: ^fastapi_backend/.*\.py$
        pass_filenames: false

      - id: mypy
        name: mypy strict (backend)
        entry: uv run --directory fastapi_backend mypy
        language: system
        files: ^fastapi_backend/.*\.py$
        pass_filenames: false

      # ---------- API contract ----------
      - id: openapi-contract
        name: regenerate openapi.json + TS types
        entry: make openapi
        language: system
        files: ^fastapi_backend/(app|commands)/.*\.py$|^fastapi_backend/pyproject\.toml$
        pass_filenames: false

      # ---------- frontend ----------
      - id: frontend-lint
        name: eslint (frontend)
        entry: pnpm --dir nextjs-frontend lint
        language: system
        files: ^nextjs-frontend/.*\.(ts|tsx|js|mjs)$
        pass_filenames: false

      - id: frontend-format
        name: prettier (frontend)
        entry: pnpm --dir nextjs-frontend format
        language: system
        files: ^nextjs-frontend/
        pass_filenames: false

      - id: frontend-typecheck
        name: tsc (frontend)
        entry: pnpm --dir nextjs-frontend typecheck
        language: system
        files: ^nextjs-frontend/.*\.(ts|tsx)$|^nextjs-frontend/openapi\.json$
        pass_filenames: false
```

How it works:

- `**repo: local` + `language: system**`: run a command already on your machine instead of letting pre-commit download its own copy. `uv run --directory fastapi_backend ruff` uses the ruff pinned in `uv.lock`, the same one CI uses.
- `**files:**` is a regex on staged paths. A hook runs only if a matching file is staged, so a CSS-only commit skips mypy.
- `**pass_filenames: false**`: run on the whole app, not only the staged files. mypy and tsc need the whole project anyway.
- **Hooks that modify files** (ruff `--fix`, ruff format, prettier, `openapi-contract`) make the commit **fail** with "files were modified by this hook". That's intended: review the changes, `git add` them, and commit again.
- `**check-yaml --allow-multiple-documents**`: recent pnpm versions write `pnpm-lock.yaml` as several YAML documents in one file. Without the flag, the hook fails on the lockfile.

Install and run once on everything:

```bash
make install-hooks
# pre-commit installed at .git/hooks/pre-commit

git add -A
cd fastapi_backend && uv run pre-commit run --all-files; cd ..
```

Every hook should say `Passed`. If some say `Failed` because they changed files (whitespace, end-of-file), run `git add -A` and run it again until all pass.

> pre-commit is installed as a backend dev dependency, so call it through `uv run` from `fastapi_backend/`. pre-commit always switches to the git root itself, so the config at the repo root is found.

To bump `pre-commit-hooks` later: `cd fastapi_backend && uv run pre-commit autoupdate`.

### Step 28 — (Optional) VS Code settings for a monorepo

VS Code won't find a venv inside a subfolder on its own. Create `.vscode/settings.json` at the root:

```json
{
  "python.defaultInterpreterPath": "${workspaceFolder}/fastapi_backend/.venv/bin/python",
  "python.analysis.extraPaths": ["${workspaceFolder}/fastapi_backend"],
  "basedpyright.analysis.extraPaths": ["${workspaceFolder}/fastapi_backend"],
  "[python]": {
    "editor.defaultFormatter": "charliermarsh.ruff",
    "editor.formatOnSave": true,
    "editor.codeActionsOnSave": { "source.organizeImports.ruff": "explicit" }
  },
  "[typescript][typescriptreact][javascript][json]": {
    "editor.defaultFormatter": "esbenp.prettier-vscode",
    "editor.formatOnSave": true
  },
  "eslint.workingDirectories": ["nextjs-frontend"],
  "mypy-type-checker.cwd": "${workspaceFolder}/fastapi_backend"
}
```

Recommended extensions: Python (`ms-python.python`), Ruff (`charliermarsh.ruff`), Mypy Type Checker (`ms-python.mypy-type-checker`), ESLint, Prettier, Tailwind CSS IntelliSense.

**Commit Part E:**

```bash
git add Makefile .pre-commit-config.yaml
git add .vscode 2>/dev/null || true     # only if you did step 28
git commit -m "chore: root Makefile, pre-commit hooks and editor settings"
```

The hooks run on this commit, which is a good first live test.

---

## Part F — CI with GitHub Actions

### Step 29 — `.github/workflows/ci.yml`

```bash
mkdir -p .github/workflows
```

Create `.github/workflows/ci.yml`:

```yaml
name: CI

on:
  push: # every push to every branch (the plan's rule); PRs show these checks too
  workflow_dispatch: # lets you re-run it by hand from the Actions tab

concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true # a new push cancels the older run on the same branch

permissions:
  contents: read

env:
  NEXT_TELEMETRY_DISABLED: 1

jobs:
  backend:
    name: Backend · ruff, mypy, pytest
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: fastapi_backend
    steps:
      - uses: actions/checkout@v7

      - name: Install uv
        uses: astral-sh/setup-uv@v10.4.2
        with:
          working-directory: fastapi_backend
          enable-cache: true
          cache-dependency-glob: fastapi_backend/uv.lock

      - name: Install dependencies (Python from .python-version)
        run: uv sync --locked

      - name: Ruff lint
        run: uv run ruff check --output-format=github .

      - name: Ruff format
        run: uv run ruff format --check .

      - name: Mypy (strict)
        run: uv run mypy

      - name: Pytest
        run: uv run pytest

  frontend:
    name: Frontend · eslint, prettier, tsc, build
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: nextjs-frontend
    steps:
      - uses: actions/checkout@v7

      - name: Install pnpm (version from package.json "packageManager")
        uses: pnpm/action-setup@v6
        with:
          package_json_file: nextjs-frontend/package.json

      - name: Set up Node (version from .nvmrc)
        uses: actions/setup-node@v7
        with:
          node-version-file: nextjs-frontend/.nvmrc
          cache: pnpm
          cache-dependency-path: nextjs-frontend/pnpm-lock.yaml

      - name: Install dependencies
        run: pnpm install --frozen-lockfile

      - name: ESLint
        run: pnpm lint

      - name: Prettier
        run: pnpm format:check

      - name: TypeScript
        run: pnpm typecheck

      - name: Next.js build
        run: pnpm build

  contract:
    name: API contract · openapi.json ↔ TS types
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7

      - uses: astral-sh/setup-uv@v10.4.2
        with:
          working-directory: fastapi_backend
          enable-cache: true
          cache-dependency-glob: fastapi_backend/uv.lock

      - uses: pnpm/action-setup@v6
        with:
          package_json_file: nextjs-frontend/package.json

      - uses: actions/setup-node@v7
        with:
          node-version-file: nextjs-frontend/.nvmrc
          cache: pnpm
          cache-dependency-path: nextjs-frontend/pnpm-lock.yaml

      - name: Install backend deps
        working-directory: fastapi_backend
        run: uv sync --locked

      - name: Install frontend deps
        working-directory: nextjs-frontend
        run: pnpm install --frozen-lockfile

      - name: Regenerate openapi.json and schema.d.ts from the Python code
        run: make openapi

      - name: Fail if the committed contract is stale
        run: |
          if ! git diff --exit-code -- nextjs-frontend/openapi.json nextjs-frontend/lib/api/schema.d.ts; then
            echo "::error::The API contract is out of date. Run 'make openapi' and commit the result."
            exit 1
          fi

      - name: Frontend still type-checks against the regenerated contract
        working-directory: nextjs-frontend
        run: pnpm typecheck
```

Why it is built like this:

- **Three parallel jobs.** Backend and frontend checks don't depend on each other, so they run side by side. Total time is the slowest job, about 1–2 minutes.
- `**contract**` is what makes "renaming a Python field breaks the TS build" true in CI, even if someone skipped the pre-commit hook. It regenerates the contract from Python. If the committed files differ, someone forgot `make openapi`. Then it type-checks the frontend against the fresh types.
- `**uv sync --locked**` fails if `uv.lock` is out of date with `pyproject.toml` (like `pnpm install --frozen-lockfile`).
- **uv installs Python 3.13** from `.python-version`; no `setup-python` step is needed.
- `**pnpm/action-setup` before `setup-node**`: setup-node's pnpm cache needs pnpm to exist first.
- `**on: push` only**: a PR from a branch in the same repo already shows the push run's checks, so adding `pull_request` would run everything twice. In M11 you add a `pull_request` workflow for `terraform plan`.
- `**permissions: contents: read**`: least privilege for the built-in `GITHUB_TOKEN`. M11 adds `id-token: write` for AWS OIDC.
- **Version pins.** `actions/checkout@v7`, `actions/setup-node@v7` and `pnpm/action-setup@v6` are floating major tags. `astral-sh/setup-uv` doesn't publish floating major tags, so it's pinned to a full version. Check each action's releases page when you start a new milestone.

**Commit and push:**

```bash
git add .github
git commit -m "ci: backend, frontend and API-contract jobs"
git push -u origin m0
```

Watch it:

```bash
gh run watch          # live view of the latest run
# or open the Actions tab: gh browse --repo <you>/folio -- actions
```

All three jobs should go green. If one fails, read the log (`gh run view --log-failed`), fix it locally with `make check` or `make openapi`, commit and push again.

**Try on purpose:** do step 25's rename, run **only** the Python part (skip `make openapi`), and commit with `git commit --no-verify` to bypass the hook. Push. The `contract` job fails with "The API contract is out of date." Revert the commit (`git revert HEAD`) and push again.

---

## Part G — ADRs, README, PR, tag, template repo

### Step 30 — Decision records in `docs/adr/`

The plan says to write a five-line ADR whenever you choose between two options. Create the template first.

`docs/adr/0000-template.md`:

```markdown
# NNNN. Title in the imperative ("Use X for Y")

- **Date:** YYYY-MM-DD · **Status:** Proposed | Accepted | Superseded by NNNN
- **Context:** what forces the decision; the options you weighed.
- **Decision:** what you chose.
- **Consequences:** what gets easier, what gets harder, what you'd watch for.
- **Revisit when:** the signal that would make you reopen it.
```

M0 made two real decisions. Write them in your own words. Suggested content:

`docs/adr/0001-monorepo-layout.md`:

- **Context:** the plan suggests `apps/api` and `apps/web`; the nextjs-fastapi-template uses `fastapi_backend/` and `nextjs-frontend/` with a root Makefile. The options were `apps/`*, a separate repo per app, or the template's layout.
- **Decision:** one repo, two sibling apps named like the template, each with its own package manager (uv and pnpm), glued by a root Makefile, pre-commit and CI. No JS or Python workspace tooling (Turborepo, uv workspaces).
- **Consequences:** one PR can change API and UI together, and the contract check works. Each app's tooling stays standard. Every command needs `cd <app>`, which the Makefile hides.
- **Revisit when:** a second Python service or a shared TS package appears (uv workspace or pnpm workspace).

`docs/adr/0002-api-contract-via-committed-openapi.md`:

- **Context:** the frontend needs types for the API. The options were: hand-written types; generating from the live `/openapi.json` URL; generating from a committed `openapi.json` file; and `@hey-api/openapi-ts` (template) vs `openapi-typescript` + `openapi-fetch` (plan).
- **Decision:** the backend exports `openapi.json` into `nextjs-frontend/` with `make openapi`; `openapi-typescript` generates types-only `schema.d.ts`; `openapi-fetch` provides the typed runtime client. Both generated files are committed, and CI fails if they are stale.
- **Consequences:** the frontend builds without a running API, API changes are visible in PR diffs, and renaming a field breaks `tsc`. You must remember `make openapi` (mitigated by the pre-commit hook and CI).
- **Revisit when:** the frontend needs generated React Query hooks or Zod validators (consider `openapi-react-query` or hey-api plugins).

### Step 31 — Root `README.md`

Replace the one-liner with something like:

```markdown
# Folio

Multi-tenant "chat with your documents": FastAPI + Next.js + Terraform on AWS.
Learning project. See [docs/plan.md](docs/plan.md) for the milestone plan.

## Layout

| Path | What |
| --- | --- |
| `fastapi_backend/` | FastAPI app (Python 3.13, uv) |
| `nextjs-frontend/` | Next.js 16 app (pnpm) |
| `docs/adr/` | Architecture decision records |
| `docs/milestones/` | Step-by-step guides per milestone |

## Prerequisites

uv, Node 24 (see `nextjs-frontend/.nvmrc`), pnpm, GNU make.

## Quick start

```bash
make install                                   # uv sync + pnpm install + git hooks
cp fastapi_backend/.env.example fastapi_backend/.env
cp nextjs-frontend/.env.example nextjs-frontend/.env.local
make dev                                       # API :8000, web :3000
```

Open http://localhost:3000. You should see "API healthy".

## Everyday commands

| Command | Does |
| --- | --- |
| `make check` | lint + typecheck + tests, both apps (what CI runs) |
| `make openapi` | regenerate `openapi.json` and TS types after changing the API |
| `make format` | auto-format both apps |
| `make test` | backend tests |

## Milestones

| Tag | Milestone |
| --- | --- |
| `m0` | Toolchain and walking skeleton |

```

**Fresh-clone test (important).** Prove the README works on a clean checkout:

```bash
cd /tmp && rm -rf folio-check && git clone <your-repo-url> folio-check && cd folio-check
git switch m0
make install && make check
cd .. && rm -rf folio-check
```

If anything only worked on your machine because of a leftover file, this finds it.

### Step 32 — Open the PR

```bash
git add docs README.md
git commit -m "docs: ADRs 0001-0002 and README"
git push

gh pr create --base main --head m0 \
  --title "M0: toolchain and walking skeleton" \
  --body "$(cat <<'EOF'
## What
- FastAPI app factory with pydantic-settings, lifespan, CORS, /healthz and /readyz
- Next.js 16 status page calling the API through a typed openapi-fetch client
- Contract: FastAPI -> openapi.json -> openapi-typescript, checked in CI
- ruff, mypy --strict, pytest (anyio + httpx ASGITransport), pre-commit, root Makefile
- ADR 0001 (monorepo layout), ADR 0002 (API contract)

## Done when
- [x] `make dev` shows "API healthy"
- [x] CI green (backend, frontend, contract)
- [x] Renaming a response field breaks `pnpm typecheck` / CI contract job
EOF
)"
```

Read your own PR's "Files changed" tab as if reviewing someone else's code. Check that no `.env`, `.venv` or `node_modules` slipped in.

Optional but recommended: protect `main` so CI must pass before merging (GitHub → Settings → Branches → add rule for `main` → require status checks `Backend · ruff, mypy, pytest`, `Frontend · …` and `API contract · …`).

### Step 33 — Merge and tag `m0`

```bash
gh pr merge --merge --delete-branch     # merge commit keeps your step-by-step commits
git switch main && git pull

git tag -a m0 -m "M0: toolchain and walking skeleton"
git push origin m0
```

Later you can run `git diff m0 m1 -- fastapi_backend/app` to see exactly what a milestone changed.

### Step 34 — Save the reusable Phase 0 template

The plan says M0 also produces your Phase 0 Python template (uv, Python 3.13, ruff, mypy, pytest, pre-commit) for the AI roadmap. Extract the backend-only parts into their own repo:

```bash
cd ~/Development/opensource-projects
mkdir python-service-template && cd python-service-template
git init -b main

# copy the reusable bits from Folio
cp -R ../folio/fastapi_backend/{app,tests,commands,pyproject.toml,uv.lock,.python-version,.env.example} .
cp ../folio/.gitignore .
```

Then adapt:

1. In `pyproject.toml`, rename `folio-api` → `python-service-template` and set `known-first-party` as needed.
2. Make a Python-only `.pre-commit-config.yaml`: keep the `pre-commit-hooks` block and the three backend hooks, change `uv run --directory fastapi_backend ...` to plain `uv run ...`, and drop the contract and frontend hooks.
3. Make a Python-only `.github/workflows/ci.yml`: just the `backend` job without `working-directory`.
4. Remove `commands/generate_openapi.py` if you don't want the FastAPI bits, or keep it for API projects.
5. Run `uv sync && uv run pre-commit install && uv run pre-commit run --all-files && uv run pytest`.
6. Push and mark it as a template:

```bash
gh repo create python-service-template --private --source=. --push
gh repo edit --template
```

New projects then start with `gh repo create my-new-thing --template <you>/python-service-template`.

---

## Final checklist

Run through this before calling M0 done.

**Behaviour**

- [ ] `make dev` → http://localhost:3000 shows **"API healthy"** with service, version and environment.
- [ ] API logs show `startup: …` on boot and `shutdown: …` on `Ctrl-C`.
- [ ] `curl localhost:8000/healthz` and `/readyz` return the expected JSON; `/docs` works.
- [ ] CORS experiment done: wrong origin → browser blocked, curl still worked, server logged 200.
- [ ] Rename experiment done: `status` → `state` made `pnpm typecheck` fail; reverted.

**Quality gates**

- [ ] `make check` passes locally (ruff, ruff format, mypy strict, eslint, prettier, tsc, 10 pytest tests).
- [ ] `pnpm build` passes.
- [ ] `uv run pre-commit run --all-files` → all `Passed`.
- [ ] CI on GitHub: `backend`, `frontend` and `contract` all green.
- [ ] Contract experiment: a stale `openapi.json` made the `contract` job fail.

**Repo hygiene**

- [ ] `.env`, `.env.local`, `.venv/`, `node_modules/` are **not** in git; both `.env.example` files **are**.
- [ ] `uv.lock`, `pnpm-lock.yaml`, `openapi.json` and `lib/api/schema.d.ts` **are** committed.
- [ ] Fresh-clone test passed.
- [ ] ADR 0001 and 0002 written in your own words.
- [ ] PR merged, `m0` tag pushed.
- [ ] `python-service-template` repo created and marked as a template.

**Can you explain…** (say it out loud or write it in the PR description)

- [ ] why `get_settings()` is wrapped in `lru_cache`, and why tests pass `_env_file=None`?
- [ ] what runs before and after `yield` in the lifespan, and why `ASGITransport` skips it?
- [ ] why `/healthz` must never check the database?
- [ ] why a CORS-blocked request still reached your server?
- [ ] why the OpenAPI schema is a committed file rather than fetched from a running server?

---

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `ModuleNotFoundError: No module named 'app'` | You ran from the repo root. Run backend commands from `fastapi_backend/`, or via `make`. |
| `pydantic_core... ValidationError ... cors_origins ... Input should be a valid list` | `CORS_ORIGINS` in `.env` must be JSON: `["http://localhost:3000"]`, with brackets and double quotes. |
| `[Errno 48] Address already in use` on :8000 or :3000 | A previous server is still running. Run `lsof -i :8000`, then `kill <pid>`. |
| The page says "API unreachable: Failed to fetch" with the API running | CORS (check `CORS_ORIGINS` in `fastapi_backend/.env` and restart), or the wrong `NEXT_PUBLIC_API_BASE_URL` (restart `pnpm dev` after editing `.env.local`). |
| The page shows the old schema or an old error after editing `.env.local` | `NEXT_PUBLIC_*` is inlined at startup or build time. Restart `pnpm dev`. |
| mypy: `Module "app..." has no attribute` or `Missing return type` | Strict mode needs a return type on every function, including `-> None`. |
| mypy complains about Pydantic `__init__` arguments | Check `plugins = ["pydantic.mypy"]` is under `[tool.mypy]` in `pyproject.toml`. |
| pytest: `async def functions are not natively supported` | The test file is missing `pytestmark = pytest.mark.anyio`, or the `anyio_backend` fixture is missing from `conftest.py`. |
| Tests pass locally but fail in CI with settings differences | A test built `Settings()` without `_env_file=None`, so it read your local `.env`. |
| pre-commit: `files were modified by this hook` | Expected for formatters and `openapi-contract`. Run `git add -A`, then commit again. |
| pre-commit `check-yaml` fails on `pnpm-lock.yaml` | Add `args: ["--allow-multiple-documents"]` to `check-yaml`. |
| `make: *** missing separator` | The Makefile recipe is indented with spaces. Use a TAB. |
| pnpm warns "Ignored build scripts: …" | Run `pnpm approve-builds` in `nextjs-frontend/` and commit the updated `pnpm-workspace.yaml`. |
| CI `uv sync --locked` fails: "lockfile needs to be updated" | You edited `pyproject.toml` by hand. Run `uv lock` (or `uv sync`) locally and commit `uv.lock`. |
| CI `pnpm install --frozen-lockfile` fails | Run `pnpm install` locally and commit `pnpm-lock.yaml`. |
| CI contract job fails | Run `make openapi` and commit `openapi.json` and `lib/api/schema.d.ts`. |
| `tsc` errors about `next-env.d.ts` or route types in CI | The `typecheck` script must be `next typegen && tsc --noEmit`. |

---

## Concepts you met in M0

| Concept | Where | Node/TS mental model | The Python/FastAPI twist |
| --- | --- | --- | --- |
| Project and env management | `uv init`, `uv add`, `uv run` | pnpm + nvm | the venv lives in `.venv/`; `uv run` means you never "activate" it |
| Lint, format, types | ruff, mypy strict | ESLint + Prettier + `tsc` | type hints are not enforced at runtime; Pydantic is where validation happens |
| Typed config | `Settings(BaseSettings)` + `@lru_cache get_settings()` | dotenv + Zod env schema | env, `.env` and defaults are merged and validated in one class |
| App factory | `create_app(settings)` | `createServer()` in tests | lets each test build an isolated app |
| Lifespan | `@asynccontextmanager` + `yield` | `server.on("listening")` + `process.on("SIGTERM")` | one function guarantees teardown of what startup created |
| Dependency injection | `Annotated[Settings, Depends(get_settings)]` | NestJS providers | resolved per request; swap with `dependency_overrides` |
| Response models | the return annotation `-> HealthResponse` | a typed `res.json<T>()` | FastAPI validates and filters output, and documents it in OpenAPI |
| Liveness vs readiness | `/healthz` vs `/readyz` | k8s probes | liveness never checks dependencies |
| CORS | `CORSMiddleware` | `cors()` middleware | browser-enforced; not a security boundary for your API |
| Async tests | anyio plugin + `httpx.AsyncClient(ASGITransport)` | Vitest + supertest | fixtures replace `beforeEach`; `ASGITransport` skips lifespan |
| Typed API contract | `openapi.json` → `openapi-typescript` → `openapi-fetch` | tRPC-like safety over REST | Pydantic models are the single source of truth |
| Git hooks | pre-commit with local `uv run` hooks | husky + lint-staged | one config at the root for both languages |
| CI | GitHub Actions with three parallel jobs | same | `uv sync --locked` ≈ `pnpm install --frozen-lockfile` |

**Next up: M1 · Data layer.** You'll add `docker-compose.yml` with `pgvector/pgvector:pg17`, fill the lifespan with `create_async_engine`, write the `get_session()` dependency with `yield`, and turn `/readyz` into a real Postgres check.
