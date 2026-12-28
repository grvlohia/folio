# Lesson: How the backend tests work

**Files covered**

- `fastapi_backend/tests/conftest.py`, the shared test setup
- `fastapi_backend/app/core/config.py`, the settings and where `.env` is configured
- `fastapi_backend/alembic/env.py`, which runs the migrations
- `fastapi_backend/app/main.py`, which turns settings into an app and a database engine

## The short version

- A **fixture** is a function that prepares something a test needs. A test asks for it by naming it as a parameter.
- `database_url` starts a temporary Postgres in Docker, runs your Alembic migrations on it, and hands out its URL.
- `settings` builds a `Settings` object with that URL. Arguments passed to `Settings(...)` beat environment variables, `.env` and the defaults.
- `app` builds the FastAPI app from those settings, and `client` sends requests to it in memory.
- `.env` is switched on by `env_file=".env"` in `config.py`. Tests switch it off with `_env_file=None`.

## 1. Fix this first: `settings` doesn't ask for `database_url`

The current file has:

```python
@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, environment="test", database_url=database_url)
```

There is no `database_url` parameter, so Python finds the name at module level. That is the **fixture object itself**, not the URL it produces. Every test that uses `client` stops with:

```text
ValidationError: 1 validation error for Settings
database_url
  Input should be a valid string [input_value=<pytest_fixture(<function...se_url ...>)>]
```

The container never starts, because nothing asked pytest to run `database_url`. Add the parameter:

```python
@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(_env_file=None, environment="test", database_url=database_url)
```

**Fixtures are connected by parameter names.** Pytest reads the signature, runs the matching fixture, and passes in its result.

The return type of `app` should change too. The function contains `yield`, so it is an async generator:

```python
@pytest.fixture
async def app(settings: Settings) -> AsyncIterator[FastAPI]:
```

That one is only a wrong type hint. It doesn't break the tests.

The rest of this lesson describes the file with both changes made.

## 2. Pytest basics you need

`conftest.py` is a special filename. Pytest loads it automatically, and its fixtures are available to every test in that folder without an import.

A fixture that uses `yield` has two halves, like `beforeEach` and `afterEach` in one function:

```python
@pytest.fixture
def thing():
    # setup: runs before the test
    yield value  # the test receives this
    # teardown: runs after the test
```

**Scope** decides how often a fixture runs:

| Scope | Runs | Used by |
| --- | --- | --- |
| function (the default) | once per test | `anyio_backend`, `settings`, `app`, `client` |
| `scope="session"` | once per `pytest` run | `database_url` |

Starting a container takes a second or more, so it happens once. Settings, the app and the client are cheap, so each test gets new ones.

The fixtures form a chain:

```text
client  →  app  →  settings  →  database_url
```

A test asks only for `client`. Pytest follows the chain and builds everything from right to left.

## 3. `conftest.py`, function by function

### `anyio_backend` (fixture)

```python
@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
```

Pytest can't run `async def` tests by itself. The anyio plugin does that for tests marked `pytest.mark.anyio`, which is why your async test files start with `pytestmark = pytest.mark.anyio`. The plugin looks for a fixture with exactly this name to choose the event loop.

### `alembic_config` (plain helper function)

```python
def alembic_config(database_url: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    cfg.attributes["configure_logger"] = False
    return cfg
```

This has no `@pytest.fixture`, so you call it yourself. The `database_url` here is an ordinary argument.

| Line | What it does |
| --- | --- |
| `Config("alembic.ini")` | Loads the same Alembic config the CLI uses. The path is relative, so run pytest from `fastapi_backend/` |
| `set_main_option("sqlalchemy.url", ...)` | Sets the target database, in memory only. The file on disk doesn't change |
| `.replace("%", "%%")` | `%` is special in `.ini` values, so a real `%` must be doubled |
| `attributes["configure_logger"] = False` | `env.py` checks this and skips its logging setup, which would interfere with pytest's log capture |

### `database_url` (session fixture)

```python
@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    with PostgresContainer(POSTGRES_IMAGE, driver="asyncpg") as postgres:
        url = postgres.get_connection_url()
        command.upgrade(alembic_config(url), "head")
        yield url
```

It starts the container, gets the URL, migrates, then hands over the URL. Sections 5 and 6 cover the details.

### `settings` (fixture)

Builds the test `Settings`. See section 4.

### `app` (fixture)

```python
@pytest.fixture
async def app(settings: Settings) -> AsyncIterator[FastAPI]:
    app = create_app(settings)
    async with LifespanManager(app):
        yield app
        await _truncate_all_tables(app.state.engine)
```

1. `create_app(settings)` builds a new app with the test settings.
2. `LifespanManager(app)` runs the startup half of `lifespan` in `main.py`. That creates the engine and stores it on `app.state.engine`.
3. `yield app` lets the test run.
4. The tables are emptied. The engine is still available at this point.
5. Leaving the `async with` block runs the shutdown half of `lifespan`.

`LifespanManager` is needed because a real server such as Uvicorn sends startup and shutdown events, but `ASGITransport` doesn't. Without it, `app.state.engine` would not exist.

### `_truncate_all_tables` (plain helper function)

```python
async def _truncate_all_tables(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE tenants, users RESTART IDENTITY CASCADE"))
```

All tests share one database, so rows must not leak from one test to the next.

- `engine.begin()` opens a transaction and commits it at the end.
- `TRUNCATE` deletes all rows but keeps the tables.
- `RESTART IDENTITY` resets auto-increment counters. Your ids are UUIDs, so it currently has no effect.
- `CASCADE` also empties tables with foreign keys to these ones.

A new table that `CASCADE` doesn't reach must be added to this list by hand.

### `client` (fixture)

```python
@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
```

`AsyncClient` is an HTTP client, similar to `axios`. `ASGITransport` makes it call the app directly in Python: no server, no port, no network. `http://testserver` is a placeholder that lets you write `client.get("/healthz")`.

Only the HTTP part is in memory. Database queries go to the real container.

## 4. Settings: defaults, `.env` and test overrides

### Where `.env` is configured

This line in `app/core/config.py`:

```python
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
```

- `BaseSettings`, from `pydantic-settings`, adds the ability to read values from outside the code.
- `env_file=".env"` names the file to read. The path is relative to the folder you run from, and a missing file is not an error.
- `extra="ignore"` allows keys in `.env` that have no matching field.

Names match without regard to case, so `DATABASE_URL` fills `database_url`.

### Who wins

The order is built into `pydantic-settings`. For each field, the first source with a value wins:

| Priority | Source | Example |
| --- | --- | --- |
| 1 | Arguments to `Settings(...)` | `Settings(environment="test")` |
| 2 | Real environment variables | `ENVIRONMENT=dev` set in your shell |
| 3 | The `.env` file | `ENVIRONMENT=local` |
| 4 | The default in the class | `environment: ... = "local"` |

So `.env` overrides the defaults in `config.py`, but a real environment variable overrides `.env`. (There is also a secrets-directory source between 3 and 4, which this project doesn't use.)

### How the tests override it

```python
Settings(_env_file=None, environment="test", database_url=database_url)
```

| Argument | Effect |
| --- | --- |
| `_env_file=None` | Not a field. It replaces `env_file=".env"` for this one object, so your `.env` is skipped |
| `environment="test"` | Priority 1, so it always wins |
| `database_url=database_url` | Priority 1. Left is the field name, right is the value from the fixture. Pydantic wraps the string in `SecretStr` |

Every other field falls back to a real environment variable, then the default. `_env_file=None` skips only the **file**: if your shell has `LOG_LEVEL=DEBUG` exported, the tests still see it.

### How the app receives them

In `create_app` (`app/main.py`), the object goes to two places:

```python
app.state.settings = settings                              # lifespan reads this to create the engine
app.dependency_overrides[get_settings] = _settings_override  # endpoints using SettingsDep get this
```

The first makes the engine connect to the container. The second makes `/healthz` report `"environment": "test"`.

`main.py` also ends with `app = create_app()`. Importing `create_app` runs that line, which builds a second, normal app that **does** read your `.env`. The fixtures never use it, and it never connects to a database because its lifespan never runs. But an invalid value in `.env` can still break the test run at import.

## 5. The throwaway container and its URL

```python
with PostgresContainer(POSTGRES_IMAGE, driver="asyncpg") as postgres:
    url = postgres.get_connection_url()
```

**Creating it.** The `with` statement controls the container's life:

1. Entering the block asks Docker to start `pgvector/pgvector:pg17`, downloading it if needed.
2. Testcontainers waits until a `select version()` query succeeds inside the container.
3. Leaving the block stops and removes the container and its data.

`pgvector/pgvector` is Postgres with the `vector` extension available, which your first migration enables. Docker must be running. You don't need `make up`, because the tests don't use the Compose database.

**Getting the URL.** `get_connection_url()` assembles it from parts the container object already knows. From a real run:

```text
postgresql+asyncpg://test:test@localhost:65007/test
```

| Part | Where it comes from |
| --- | --- |
| `postgresql+asyncpg` | `driver="asyncpg"`, the async driver your engine uses |
| `test:test` | Username and password, both `test` by default |
| `localhost:65007` | Your machine, and a random free port chosen by Docker |
| `/test` | The database name, `test` by default |

- The `test` defaults change if `POSTGRES_USER`, `POSTGRES_PASSWORD` or `POSTGRES_DB` are set in your shell.
- Postgres listens on 5432 **inside** the container. Docker maps that to a random port outside, so it can't clash with your development database.

**Cleaning up.** Because `yield url` is inside the `with` block, the container stays up while the tests run. After the last test, pytest resumes the fixture, the block ends and the container is removed. You may also see a `testcontainers/ryuk` container. It is a helper that cleans up if the test process crashes.

## 6. Where the migrations run

This line in the `database_url` fixture:

```python
command.upgrade(alembic_config(url), "head")
```

It is the Python version of `uv run alembic upgrade head`, pointed at the container. It then runs `alembic/env.py`, where this check matters:

```python
if not config.get_main_option("sqlalchemy.url"):
    url = get_settings().database_url.get_secret_value()
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
```

| Who runs Alembic | `sqlalchemy.url` | Database migrated |
| --- | --- | --- |
| You, with `make migrate` | Empty in `alembic.ini` | The one in your settings or `.env` |
| The tests | Already set by `alembic_config(url)` | The container |

That `if` is what keeps the test migrations away from your development database.

`env.py` then connects and runs each file in `alembic/versions/`. Yours enables `vector` and creates `tenants` and `users`.

Two design choices:

- **Migrations instead of `Base.metadata.create_all()`.** `create_all` would build tables from the models and never test the migration files.
- **`database_url` is a normal `def`, not `async def`.** `env.py` calls `asyncio.run()`, which fails if an event loop is already running. Async fixtures run inside one.

## 7. The whole flow, with an example

You could save this as `tests/test_tenants.py`:

```python
import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.anyio


async def test_create_then_read_tenant(client: AsyncClient) -> None:
    created = await client.post("/tenants", json={"name": "Acme"})
    assert created.status_code == 201

    tenant_id = created.json()["id"]
    fetched = await client.get(f"/tenants/{tenant_id}")

    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Acme"
```

What happens when you run `uv run pytest`:

```text
Start
  pytest loads conftest.py and finds the tests

Once per run
  database_url   start container → get URL → alembic upgrade head

For each test that uses client
  settings       Settings(environment="test", database_url=<container URL>)
  app            create_app(settings) → lifespan startup → engine created
  client         in-memory HTTP client

  TEST BODY      POST /tenants → router → service → repository → INSERT → commit
                 GET /tenants/{id} → SELECT → 200

  client         closed
  app            TRUNCATE tables → lifespan shutdown

Once, at the end
  database_url   container stopped and removed
```

Teardown runs in the reverse order of setup.

The POST and the GET use **separate sessions**, because `get_session` creates one per request. So the GET finding "Acme" proves that the POST really committed.

A test that needs no fixtures, such as `test_get_settings_is_cached`, skips all of this. If you run only that test, no container starts.

### Watch it yourself

From `fastapi_backend/`:

```bash
uv run pytest                                    # everything (or `make test` from the repo root)
uv run pytest tests/test_health.py               # one file
uv run pytest -k healthz                         # tests whose name matches
uv run pytest --setup-show tests/test_health.py  # show each fixture's setup and teardown
```

With `--setup-show`, `S` means session scope and `F` means function scope. `SETUP S database_url` appears once, while `SETUP F app` repeats for every test.

## 8. Loose ends in the current code

With the section 1 fix applied, a trial run on a copy of the project gave one failure in the existing tests:

- **`test_readyz_is_a_stub_that_reports_ready` is out of date.** It expects `"checks": {}`, but `/readyz` now returns `"checks": {"postgres": "ok"}`. Step 23 of `m1-instructions.md` has the new test.

Two things in the app differ from the M1 guide:

- **The engine is never disposed.** `lifespan` has only a comment about it after its `yield`. Step 7 adds `await engine.dispose()`. Without it, each test's app leaves its pooled connections open.
- **`/readyz` returns 200 even when Postgres is down.** The guide sets `response.status_code` to 503 before returning `not_ready`. The Step 23 tests check this.

## Check yourself

1. Why did `database_url=database_url` fail when `settings()` had no parameter?
2. `.env` says `ENVIRONMENT=dev` and your shell has `ENVIRONMENT=prod`. What does `Settings()` give? What about `Settings(_env_file=None, environment="test")`?
3. Which line stops the test migrations from touching your development database?
4. Why is `database_url` session-scoped while `app` is not?

<details>
<summary>Answers</summary>

1. The name referred to the fixture object in the module. Only a parameter makes pytest run the fixture and pass its result.
2. `prod`, because environment variables beat `.env`. Then `test`, because arguments beat everything.
3. `cfg.set_main_option("sqlalchemy.url", ...)` in `alembic_config`. Since the URL is set, `env.py` doesn't use `get_settings()`.
4. Starting and migrating a container is slow, so it is shared. The app is cheap, and a new one per test keeps tests independent.

</details>
