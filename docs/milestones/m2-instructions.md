# M2 · Authentication: step-by-step

> **Goal:** register, log in, stay logged in through silent refresh, and log out, all from the Next.js app.
>
> **Time:** about 1.5 weeks at 8–10 h (12–15 h). Parts A–B take about 2 h, Parts C–D about 4 h, Part E about 3 h, Part F about 4 h, and Part G about 1 h.
>
> **Done when:**
>
> 1. Tests cover register, login, wrong password, expired token, refresh rotation, reuse detection and logout.
> 2. The web app survives an access-token expiry without the user noticing.
> 3. (From the plan's ground rules) CI is green.

I built this milestone on a copy of your repo on Dec 29, 2026, starting from your merged M1, and the code blocks are taken from that working copy. Versions: Python 3.13, FastAPI 0.165, PyJWT 2.15, pwdlib 0.4, SQLAlchemy 2.1, Next.js 16.5. The backend suite passed (52 tests), and I tested the web app's login, refresh and logout in Chrome.

---

## Table of contents

- [What M2 adds, and where it differs from the plan](#what-m2-adds-and-where-it-differs-from-the-plan)
- [The idea: two tokens](#the-idea-two-tokens)
- [What you will have at the end](#what-you-will-have-at-the-end)
- [Part A — Branch, leftovers and settings](#part-a--branch-leftovers-and-settings) (steps 1–3)
- [Part B — Passwords and tokens](#part-b--passwords-and-tokens) (steps 4–6)
- [Part C — The refresh_tokens table](#part-c--the-refresh_tokens-table) (steps 7–8)
- [Part D — The auth module](#part-d--the-auth-module) (steps 9–15)
- [Part E — Tests](#part-e--tests) (steps 16–19)
- [Part F — The Next.js side](#part-f--the-nextjs-side) (steps 20–26)
- [Part G — CI, ADRs, PR, tag](#part-g--ci-adrs-pr-tag) (steps 27–30)
- [Final checklist](#final-checklist)
- [Troubleshooting](#troubleshooting)
- [Concepts you met in M2](#concepts-you-met-in-m2)

---

## What M2 adds, and where it differs from the plan

| Endpoint | Input | Output |
| --- | --- | --- |
| `POST /auth/register` | JSON: workspace name, email, password | `201` and the new user, who is admin of a new workspace |
| `POST /auth/token` | **form**: `username` (the email), `password` | `200`, access token in the body, refresh token in a cookie |
| `POST /auth/refresh` | the cookie | `200`, a new access token and a new cookie |
| `POST /auth/logout` | the cookie | `204`, token family revoked, cookie cleared |
| `GET /auth/me` | `Authorization: Bearer …` | `200` and the current user |

| Plan says | This guide does | Why |
| --- | --- | --- |
| — | `/auth/register` creates a workspace **and** its admin | every user needs a tenant. Joining an existing workspace is M3's invite |
| — | adds `GET /auth/me` | the web app needs to know who is logged in, and shouldn't parse JWTs to find out |
| M3 locks the M1 routes | M2 deletes the two temporary `POST` routes and requires a login on the `GET`s | `/auth/register` replaces them, as M1 promised. The "only your own workspace" rule is still M3 |
| testcontainers and `LifespanManager` in M2 | you have both since M1; M2 adds the per-test rollback | see step 16 |

> **Known gap until M3:** any logged-in user can still read any workspace by id. Closing that is what M3 is about.

What M2 does **not** do: no email verification or password reset, no login rate limit (the Redis tools arrive in M8), no role checks (M3).

---

## The idea: two tokens

HTTP is stateless, so each request must prove who sent it. Folio uses two tokens because one can't be both quick to check and easy to cancel.

| | Access token | Refresh token |
| --- | --- | --- |
| What it is | a JWT: signed JSON | a random 256-bit string |
| Lives for | 15 minutes | 30 days, but works **once** |
| How the API checks it | verifies the signature | looks up its hash in Postgres |
| Can it be cancelled? | not on its own; it just expires | yes, instantly: it's a database row |
| Where the browser keeps it | a JavaScript variable | an `HttpOnly` cookie JavaScript can't read |
| Sent to | every API route | only `/auth/*` |

```text
 Browser                                   API                              Postgres
    │ POST /auth/token (email, password)    │                                   │
    │──────────────────────────────────────▶│ verify Argon2 hash                │
    │                                       │ INSERT refresh token A ──────────▶│ family 1: A
    │◀── body: access JWT · cookie: A ──────│                                   │
    │                                       │                                   │
    │ GET /tenants/… (Bearer JWT)           │                                   │
    │──────────────────────────────────────▶│ check signature and expiry        │
    │◀── 200 ───────────────────────────────│                                   │
    │            … 15 minutes later …       │                                   │
    │ GET /tenants/… ──────────────────────▶│ expired                           │
    │◀── 401 ───────────────────────────────│                                   │
    │ POST /auth/refresh (cookie A) ───────▶│ revoke A, INSERT B ──────────────▶│ family 1: A (revoked), B
    │◀── body: new JWT · cookie: B ─────────│                                   │
    │ GET /tenants/… (new JWT) ────────────▶│                                   │
    │◀── 200 ───────────────────────────────│   the user noticed nothing        │
```

**Rotation and reuse detection.** Each refresh replaces the token. All tokens descended from one login share a `family_id`. If a *used* token shows up again, two parties hold copies: the user and a thief. The API can't tell which one is calling, so it revokes the whole family and both must log in again.

```text
 thief copies A → user refreshes, A becomes B → thief sends A → A is already revoked → revoke the family: B dies too
```

> **Node analogy:** the access token is what `jsonwebtoken` gives you, and the refresh token is a session id in the style of `express-session`, stored in Postgres and replaced on every use.

---

## What you will have at the end

New and changed files only (`★` new, `✎` changed):

```text
folio/
├── README.md                                  ✎ auth section
├── docs/adr/
│   ├── 0005-rotate-refresh-tokens-in-an-httponly-cookie.md   ★
│   └── 0006-keep-the-access-token-in-memory.md               ★
├── fastapi_backend/
│   ├── .env.example                           ✎ JWT_SECRET, TTLs, cookie flag
│   ├── pyproject.toml, uv.lock                ✎ pyjwt
│   ├── alembic/versions/…_create_refresh_tokens.py   ★
│   ├── app/
│   │   ├── main.py                            ✎ dispose the engine (M1 leftover)
│   │   ├── models.py                          ✎ registers RefreshToken
│   │   ├── api/router.py                      ✎ includes auth
│   │   ├── core/
│   │   │   ├── config.py                      ✎ auth settings
│   │   │   ├── errors.py                      ✎ InvalidCredentialsError, InvalidTokenError
│   │   │   └── security.py                    ✎ verify passwords, JWTs, refresh tokens
│   │   └── modules/
│   │       ├── auth/                          ★ models, schemas, repository, service, deps, router
│   │       ├── tenants/                       ✎ POST removed, GET needs a login
│   │       └── users/router.py                ✎ POST removed, GETs need a login
│   └── tests/
│       ├── conftest.py                        ✎ per-test rollback, auth helpers
│       ├── test_auth.py                       ★
│       ├── test_security.py                   ★
│       └── test_{cors,migrations,settings,tenants,users}.py   ✎
└── nextjs-frontend/
    ├── openapi.json, lib/api/schema.d.ts      ✎ regenerated
    ├── lib/api/config.ts                      ★ API base URL
    ├── lib/api/clients.ts                     ✎ uses authFetch
    ├── lib/auth/auth-api.ts                   ★ client that sends cookies
    ├── lib/auth/session.ts                    ★ token in memory, silent refresh
    ├── components/auth/*.tsx                  ★ provider, guard, field, two forms
    ├── components/dashboard.tsx               ★
    └── app/
        ├── layout.tsx, page.tsx               ✎
        ├── (auth)/layout.tsx                  ★
        ├── (auth)/login/page.tsx              ★
        ├── (auth)/register/page.tsx           ★
        └── dashboard/page.tsx                 ★
```

---

## Part A — Branch, leftovers and settings

### Step 1 — Start the `m2` branch

```bash
cd ~/Development/opensource-projects/folio
git switch main && git pull
git switch -c m2
make up && make migrate
make test          # 23 passed
```

### Step 2 — Fix what M1 left behind

I reviewed the repo before writing this. The layers, models, migration and tests are in good shape. These are the loose ends. Fix the first three now, in their own commit.

**1. The database pool is never closed.** `lifespan` in `app/main.py` has the comment about `engine.dispose()` but not the call. Replace everything after `yield`:

```python
    yield
    # Everything after `yield` runs once at shutdown.
    await engine.dispose()
    logger.info("shutdown: %s (database pool closed)", settings.app_name)
```

**2. SQL logging is on by default.** In `app/core/config.py`, `database_echo` defaults to `True`. That floods the logs, and the logged values include password hashes and, from now on, token hashes. Change the default to `False`. If you like seeing the SQL, set `DATABASE_ECHO=true` in your own `.env`.

**3. A test that passes for the wrong reason.** `tests/test_cors.py` requests `/healtz` (a typo). It gets a 404, but the CORS middleware adds its header to 404s too, so the test is green. Change the first test to:

```python
async def test_allowed_origin_gets_cors_header(client: AsyncClient) -> None:
    response = await client.get("/healthz", headers={"Origin": ALLOWED})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ALLOWED
    # Without this header the browser drops the refresh cookie on cross-origin calls.
    assert response.headers["access-control-allow-credentials"] == "true"
```

The lesson: assert the status code first, or a test can pass on an error page.

**Optional, not needed for M2:**

- The async physics lab (M1 Part F) isn't in the repo, though the `enable_lab` setting is. It's worth doing: step 11 relies on the idea that slow CPU work must leave the event loop.
- ADRs 0003 and 0004 from M1 step 30 are missing. This guide starts at 0005 to leave room for them. ADR 0002 still has the template's title and date.
- The code block at the end of `README.md` is never closed (add the three backticks), and M1's "Database" table isn't there yet.

```bash
make test
git add -A && git commit -m "fix: close the db pool, quiet SQL logs, fix the CORS test"
```

### Step 3 — PyJWT and the auth settings

```bash
cd fastapi_backend
uv add pyjwt
uv run python -c "import jwt; print(jwt.__version__)"     # 2.15.x
```

The package is `pyjwt`, the import is `jwt`. (`uv add jwt` installs a different project.) Older tutorials use `python-jose`; the FastAPI docs have moved to PyJWT. Login forms need `python-multipart`, which `fastapi[standard]` already installed.

The whole `app/core/config.py`:

```python
"""Application settings, read from environment variables and an optional .env file."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Good enough for your laptop and for tests; refused everywhere else (see the validator below).
DEV_JWT_SECRET = "dev-only-secret-do-not-use-anywhere-else"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Folio API"
    app_version: str = "0.1.0"
    environment: Literal["local", "test", "dev", "prod"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Origins allowed to call the API from a browser. Read from env as JSON
    # CORS_ORIGINS = '["https://localhost:3000"]'
    cors_origins: list[str] = ["http://localhost:3000"]

    # Set to an empty string to hide /docs, /redoc and /openapi.json
    openapi_url: str = "/openapi.json"

    # SecretStr hides the password in repr() and logs; call .get_secret_value() to use it.
    database_url: SecretStr = SecretStr("postgresql+asyncpg://folio:folio@localhost:5432/folio")
    database_echo: bool = False  # log every SQL statement
    database_pool_size: int = 5
    database_max_overflow: int = 10

    # --- Async physics lab ---
    enable_lab: bool = False

    # --- Auth (M2) ---
    # HS256 needs at least 32 bytes. Generate one with: openssl rand -hex 32
    jwt_secret: SecretStr = Field(default=SecretStr(DEV_JWT_SECRET), min_length=32)
    access_token_ttl_seconds: int = 15 * 60
    refresh_token_ttl_days: int = 30
    # Secure cookies work on http://localhost in Chrome and Firefox. Safari needs False locally.
    refresh_cookie_secure: bool = True

    @model_validator(mode="after")
    def _require_real_jwt_secret(self) -> Self:
        if (
            self.environment in ("dev", "prod")
            and self.jwt_secret.get_secret_value() == DEV_JWT_SECRET
        ):
            raise ValueError("JWT_SECRET must be set when ENVIRONMENT is dev or prod")
        return self


@lru_cache
def get_settings() -> Settings:
    """
    Builds Settings once per process; every later call returns the cached object.
    """
    return Settings()
```

- `jwt_secret` signs the access tokens. Anyone who has it can mint a token for any user, so it's a `SecretStr` like the database URL.
- **The validator** is the important part. A default secret keeps `make dev` and tests free of setup, but it is public (it's in git). A deployed app that silently used it would be wide open, so with `ENVIRONMENT=dev` or `prod` the app refuses to start. A crash at startup beats a security hole you never notice.
- `min_length=32`: HS256's key should be at least 256 bits.
- `access_token_ttl_seconds` is in seconds so you can set it to 60 for the experiments in step 26.
- `refresh_cookie_secure`: Chrome and Firefox treat `http://localhost` as trustworthy and accept `Secure` cookies there. Safari doesn't, hence the switch. It must be `True` everywhere else.

Append to `.env.example` (and to your own `.env`):

```dotenv
# Auth (M2)
# Required when ENVIRONMENT is dev or prod. Generate one with: openssl rand -hex 32
# JWT_SECRET=
ACCESS_TOKEN_TTL_SECONDS=900
REFRESH_TOKEN_TTL_DAYS=30
# Set to false only if you test with Safari on http://localhost.
REFRESH_COOKIE_SECURE=true
```

**Checkpoint:**

```bash
ENVIRONMENT=prod uv run python -c "from app.core.config import Settings; Settings(_env_file=None)"
# ... Value error, JWT_SECRET must be set when ENVIRONMENT is dev or prod
```

---

## Part B — Passwords and tokens

### Step 4 — Two domain errors: `app/core/errors.py`

Append:

```python
class InvalidCredentialsError(DomainError):
    """Wrong email or wrong password. Deliberately doesn't say which."""


class InvalidTokenError(DomainError):
    """An access or refresh token that is missing, malformed, expired, revoked or unknown."""
```

### Step 5 — `app/core/security.py`

```python
"""Passwords (Argon2), access tokens (JWT) and refresh tokens (random strings)."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash
from pydantic import BaseModel, ValidationError

from app.core.errors import InvalidTokenError

JWT_ALGORITHM = "HS256"

# Argon2id with pwdlib's recommended parameters
password_hash = PasswordHash.recommended()

# Verified against when the email is unknown, so both failures cost one Argon2 run.
DUMMY_PASSWORD_HASH = password_hash.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return password_hash.verify(password, hashed_password)


class AccessTokenClaims(BaseModel):
    """The payload of an access token: signed, not encrypted. Anyone can read it."""

    sub: uuid.UUID
    tenant_id: uuid.UUID
    role: str
    tier: str
    jti: uuid.UUID
    iat: datetime
    exp: datetime


def create_access_token(
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    role: str,
    tier: str,
    secret: str,
    ttl: timedelta,
) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "tenant_id": str(tenant_id),
        "role": role,
        "tier": tier,
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + ttl,
    }
    return jwt.encode(payload, secret, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str, *, secret: str) -> AccessTokenClaims:
    """Check the signature and expiry, then the shape. Any failure is InvalidTokenError."""
    try:
        # `algorithms` is a fixed allow-list. Never take it from the token's own header.
        payload = jwt.decode(
            token, secret, algorithms=[JWT_ALGORITHM], options={"require": ["exp", "sub"]}
        )
        return AccessTokenClaims.model_validate(payload)
    except (jwt.PyJWTError, ValidationError) as exc:
        raise InvalidTokenError("invalid or expired access token") from exc


def generate_refresh_token() -> str:
    """256 bits from the operating system's CSPRNG, URL-safe (43 characters)."""
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    """SHA-256, not Argon2: the input is already 256 random bits, so nobody can guess it."""
    return hashlib.sha256(token.encode()).hexdigest()
```

**What a JWT is.** Three base64url parts joined by dots: `header.payload.signature`. The signature is an HMAC over the first two, using your secret. So a client can *read* the payload but can't *change* it. Never put anything secret in there.

| Claim | Meaning | Used by |
| --- | --- | --- |
| `sub` | subject: the user id (must be a string) | `get_current_user` |
| `tenant_id`, `role`, `tier` | copied from the user when the token is issued | later milestones, for checks that don't need the database |
| `exp`, `iat` | expires at, issued at | PyJWT rejects an expired token by itself |
| `jti` | a unique id for this token | a denylist, if you ever need one |

**The copies can be stale.** If an admin upgrades a user to Pro, their token says `free` until it is refreshed, up to 15 minutes later. That delay is the price of not asking the database, and a reason to keep the lifetime short.

**`algorithms=[JWT_ALGORITHM]` is a security control.** A JWT's header names its own algorithm, and early libraries believed it: an attacker could send `"alg": "none"` with no signature at all. Your code decides which algorithm is acceptable, never the token.

**Two hash functions, on purpose:**

| | Password | Refresh token |
| --- | --- | --- |
| Chosen by | a human, so it can be guessed | the operating system: 2²⁵⁶ possibilities |
| If the database leaks | an attacker tries a dictionary | guessing is hopeless |
| Hash | Argon2: slow and salted | SHA-256: fast and unsalted |
| Lookup | by email, then verify | directly by hash, so the same input must give the same hash |

Storing only the hash means a leaked database backup contains no usable sessions.

**`secrets`, not `random`.** `random` is predictable once you have seen enough of its output. `secrets` is Python's `crypto.randomBytes`.

`DUMMY_PASSWORD_HASH` is explained in step 11.

### Step 6 — Unit tests for the token functions: `tests/test_security.py`

These are pure functions, so the tests need no app, database or event loop.

```python
"""Pure unit tests: no app, no database, no event loop."""

import uuid
from datetime import timedelta

import jwt
import pytest

from app.core.errors import InvalidTokenError
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)

SECRET = "a-test-secret-that-is-long-enough-123"
USER_ID = uuid.uuid4()
TENANT_ID = uuid.uuid4()


def make_token(*, secret: str = SECRET, ttl: timedelta = timedelta(minutes=15)) -> str:
    return create_access_token(
        user_id=USER_ID, tenant_id=TENANT_ID, role="admin", tier="free", secret=secret, ttl=ttl
    )


def test_password_round_trip() -> None:
    hashed = hash_password("correct-horse")

    assert verify_password("correct-horse", hashed)
    assert not verify_password("wrong-horse", hashed)
    assert hash_password("correct-horse") != hashed  # a fresh salt every time


def test_access_token_round_trip() -> None:
    claims = decode_access_token(make_token(), secret=SECRET)

    assert claims.sub == USER_ID
    assert claims.tenant_id == TENANT_ID
    assert (claims.role, claims.tier) == ("admin", "free")
    assert claims.exp - claims.iat == timedelta(minutes=15)


def test_every_access_token_has_its_own_jti() -> None:
    first, second = (decode_access_token(make_token(), secret=SECRET) for _ in range(2))

    assert first.jti != second.jti


def _payload_swapped() -> str:
    """One token's signature on another token's payload."""
    header, _, signature = make_token().split(".")
    _, other_payload, _ = make_token().split(".")
    return f"{header}.{other_payload}.{signature}"


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(make_token(ttl=timedelta(seconds=-1)), id="expired"),
        pytest.param(make_token(secret="another-secret-that-is-long-enough-1"), id="wrong-key"),
        pytest.param(_payload_swapped(), id="payload-swapped"),
        pytest.param(jwt.encode({"sub": str(USER_ID)}, SECRET), id="no-expiry"),
        pytest.param(
            jwt.encode({"sub": str(USER_ID), "exp": 9999999999}, None, algorithm="none"),
            id="alg-none",
        ),
        pytest.param("not-a-jwt", id="garbage"),
    ],
)
def test_bad_access_tokens_are_rejected(token: str) -> None:
    with pytest.raises(InvalidTokenError):
        decode_access_token(token, secret=SECRET)


def test_refresh_tokens_are_random_and_hash_deterministically() -> None:
    token = generate_refresh_token()

    assert len(token) == 43  # 32 bytes, base64url without padding
    assert generate_refresh_token() != token
    assert hash_refresh_token(token) == hash_refresh_token(token)
    assert token not in hash_refresh_token(token)
```

```bash
uv run pytest tests/test_security.py -q      # 10 passed
```

`parametrize` is Jest's `test.each`. Each bad token is a real attack or accident.

**Try on purpose:** in `decode_access_token`, add `"verify_signature": False` to `options`. Predict which of the six bad tokens get through, then run the tests.

<details>
<summary>Answer</summary>

`expired`, `wrong-key` and `payload-swapped`. Expiry goes too, because PyJWT skips its other checks when you turn the signature check off. The rest still fail, but only by luck: they lack claims that Folio requires. Revert the change.

</details>

---

## Part C — The refresh_tokens table

### Step 7 — The model: `app/modules/auth/models.py`

```bash
mkdir -p app/modules/auth && touch app/modules/auth/__init__.py
```

```python
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin


class RefreshToken(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One row per issued refresh token. A login starts a family; each refresh adds a row."""

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    family_id: Mapped[uuid.UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
```

- `token_hash` is unique. That gives you the index for the lookup and guarantees one row per token.
- `revoked_at` is a nullable timestamp, not a boolean. It answers "is it revoked?" and "when?" with one column.
- Rows are marked revoked, not deleted. **Reuse detection depends on that:** a deleted token would look like an unknown one, and you'd miss the theft.
- `ondelete="CASCADE"`: deleting a user ends their sessions.

The table grows by one row per refresh. A scheduled cleanup of expired rows fits in M5, once you have Celery.

Register the model in `app/models.py`:

```python
"""Import every model so Base.metadata knows all tables (Alembic reads this)."""

from app.core.db import Base
from app.modules.auth.models import RefreshToken
from app.modules.tenants.models import Tenant
from app.modules.users.models import User

__all__ = ["Base", "RefreshToken", "Tenant", "User"]
```

### Step 8 — The second migration

```bash
uv run alembic revision --autogenerate -m "create refresh tokens"
# Detected added table 'refresh_tokens'
# Detected added index 'ix_refresh_tokens_family_id' on '('family_id',)'
# Detected added index 'ix_refresh_tokens_user_id' on '('user_id',)'
```

You will see ruff print some `E501 Line too long` errors here. The formatter runs right after and fixes them.

Read the file, as always. Check that `down_revision` is your first migration's id, that there is a unique constraint on `token_hash`, and that `downgrade()` drops the table. This time nothing needs editing by hand. The upgrade part looks like this:

```python
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        # created_at, updated_at ...
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_refresh_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_tokens_token_hash")),
    )
```

```bash
uv run alembic upgrade head
uv run alembic downgrade -1 && uv run alembic upgrade head     # it can be undone
docker compose exec postgres psql -U folio -d folio -c '\d refresh_tokens'
```

---

## Part D — The auth module

The same four layers as M1, plus `deps.py` for "who is calling?".

### Step 9 — `app/modules/auth/schemas.py`

```python
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    workspace_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class TokenResponse(BaseModel):
    """The OAuth2 token response. The refresh token is not here: it travels in a cookie."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int  # seconds
```

`TokenResponse` uses the field names from the OAuth2 standard, so `/docs` and other OAuth2 clients understand it. There is no `role` in `RegisterRequest`: the client doesn't get to choose.

### Step 10 — `app/modules/auth/repository.py`

```python
import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import RefreshToken


class RefreshTokenRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, token: RefreshToken) -> RefreshToken:
        self.session.add(token)
        await self.session.flush()
        return token

    async def get_by_hash_for_update(self, token_hash: str) -> RefreshToken | None:
        """Load the row and lock it until the transaction ends (SELECT ... FOR UPDATE).

        Two requests presenting the same token then run one after the other, so only one
        of them can see it as unused.
        """
        result = await self.session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
        )
        return result.scalar_one_or_none()

    async def revoke_family(self, family_id: uuid.UUID, now: datetime) -> None:
        await self.session.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
```

**Why `FOR UPDATE`.** Suppose two requests present token A at the same moment. Without a lock, both read "not revoked", both rotate, and one token has produced two valid children. With the lock, the second request waits for the first to commit, then reads A as revoked. This is the M1 duplicate-email lesson again: a check followed by a write needs the database's help to be safe.

### Step 11 — `app/modules/auth/service.py`

```python
import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.core.config import Settings
from app.core.errors import InvalidCredentialsError, InvalidTokenError
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    generate_refresh_token,
    hash_refresh_token,
    verify_password,
)
from app.modules.auth.models import RefreshToken
from app.modules.auth.repository import RefreshTokenRepository
from app.modules.auth.schemas import RegisterRequest
from app.modules.tenants.models import Tenant
from app.modules.tenants.repository import TenantRepository
from app.modules.users.models import Role, User
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import UserCreate
from app.modules.users.service import UserService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IssuedTokens:
    access_token: str
    refresh_token: str


class AuthService:
    def __init__(
        self,
        *,
        users: UserRepository,
        tenants: TenantRepository,
        refresh_tokens: RefreshTokenRepository,
        settings: Settings,
    ) -> None:
        self.users = users
        self.tenants = tenants
        self.refresh_tokens = refresh_tokens
        self.settings = settings

    async def register(self, data: RegisterRequest) -> User:
        """Create a workspace and its first user, who is its admin. Both or neither."""
        tenant = await self.tenants.add(Tenant(name=data.workspace_name))
        return await UserService(self.users, self.tenants).create(
            tenant.id, UserCreate(email=data.email, password=data.password, role=Role.ADMIN)
        )

    async def login(self, email: str, password: str) -> IssuedTokens:
        user = await self.users.get_by_email(email.lower())
        # Always run Argon2 once: a fast "unknown email" would reveal who has an account.
        hashed = user.hashed_password if user else DUMMY_PASSWORD_HASH
        password_ok = await asyncio.to_thread(verify_password, password, hashed)
        if user is None or not password_ok:
            raise InvalidCredentialsError("incorrect email or password")
        return await self._issue(user, family_id=uuid.uuid4())

    async def refresh(self, refresh_token: str) -> IssuedTokens:
        """Swap a refresh token for a new pair. Each refresh token works exactly once."""
        now = datetime.now(UTC)
        stored = await self.refresh_tokens.get_by_hash_for_update(hash_refresh_token(refresh_token))
        if stored is None:
            raise InvalidTokenError("invalid refresh token")
        if stored.revoked_at is not None:
            # Someone is replaying a used token: the user or a thief, and we can't tell which.
            # The caller must let this UPDATE commit (see the router).
            await self.refresh_tokens.revoke_family(stored.family_id, now)
            logger.warning(
                "refresh token reuse: revoked family %s of user %s",
                stored.family_id,
                stored.user_id,
            )
            raise InvalidTokenError("invalid refresh token")
        if stored.expires_at <= now:
            raise InvalidTokenError("invalid refresh token")

        user = await self.users.get(stored.user_id)
        if user is None:
            raise InvalidTokenError("invalid refresh token")
        stored.revoked_at = now
        return await self._issue(user, family_id=stored.family_id)

    async def logout(self, refresh_token: str) -> None:
        """Revoke the token's family. Unknown tokens are fine: logging out can't fail."""
        stored = await self.refresh_tokens.get_by_hash_for_update(hash_refresh_token(refresh_token))
        if stored is not None:
            await self.refresh_tokens.revoke_family(stored.family_id, datetime.now(UTC))

    async def _issue(self, user: User, *, family_id: uuid.UUID) -> IssuedTokens:
        refresh_token = generate_refresh_token()
        await self.refresh_tokens.add(
            RefreshToken(
                user_id=user.id,
                family_id=family_id,
                token_hash=hash_refresh_token(refresh_token),
                expires_at=datetime.now(UTC) + timedelta(days=self.settings.refresh_token_ttl_days),
            )
        )
        access_token = create_access_token(
            user_id=user.id,
            tenant_id=user.tenant_id,
            role=user.role,
            tier=user.tier,
            secret=self.settings.jwt_secret.get_secret_value(),
            ttl=timedelta(seconds=self.settings.access_token_ttl_seconds),
        )
        return IssuedTokens(access_token=access_token, refresh_token=refresh_token)
```

- **`register` is one transaction.** The tenant is flushed first. If the email is taken, the error reaches `get_session`, which rolls back both inserts. You wrote no cleanup code; a test in step 17 proves no orphan workspace is left.
- **`login` gives one error for both failures**, and it takes the same time for both. Argon2 is slow, so returning early for an unknown email would leak who has an account. I measured the median of 20 logins:

  | | known email, wrong password | unknown email |
  | --- | --- | --- |
  | returning early | 26 ms | **4 ms** |
  | with the dummy hash | 26 ms | 26 ms |

  `/auth/register` still reveals taken emails through its `409`. Fixing that needs email verification, which Folio doesn't have.
- **`asyncio.to_thread`** keeps those slow Argon2 runs off the event loop.
- **`refresh` on a revoked token** does two things: it revokes the family *and* raises. Keep that in mind for step 13.
- **All refresh failures look the same to the caller.** Only the log says that a token was reused.
- **`logout` accepts any token.** A user who clicks "Log out" with a dead session should still end up logged out.

Logout doesn't cancel the access token, which stays valid for up to 15 minutes. The browser forgets it, so this only matters if it was stolen.

### Step 12 — The dependency chain: `app/modules/auth/deps.py`

```python
"""Who is calling? Routes that need a logged-in user depend on CurrentUserDep."""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from app.api.deps import SessionDep, SettingsDep
from app.core.errors import InvalidTokenError
from app.core.security import AccessTokenClaims, decode_access_token
from app.modules.users.models import User
from app.modules.users.repository import UserRepository

# Reads "Authorization: Bearer <token>", answers 401 if it's missing, and tells /docs
# where the login form should post.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/token")


def _unauthorized() -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_token_claims(
    token: Annotated[str, Depends(oauth2_scheme)], settings: SettingsDep
) -> AccessTokenClaims:
    try:
        return decode_access_token(token, secret=settings.jwt_secret.get_secret_value())
    except InvalidTokenError as exc:
        raise _unauthorized() from exc


TokenClaimsDep = Annotated[AccessTokenClaims, Depends(get_token_claims)]


async def get_current_user(claims: TokenClaimsDep, session: SessionDep) -> User:
    user = await UserRepository(session).get(claims.sub)
    if user is None:  # deleted after the token was issued
        raise _unauthorized()
    return user


CurrentUserDep = Annotated[User, Depends(get_current_user)]
```

FastAPI resolves this from the inside out, once per request:

```text
 route(user: CurrentUserDep)
   └── get_current_user            load the user             401 if deleted
         ├── get_token_claims      verify the JWT            401 if invalid or expired
         │     ├── oauth2_scheme   read the Bearer header    401 if missing
         │     └── SettingsDep
         └── SessionDep            the same session the route uses
```

- A route becomes protected by *asking for a user*. There's no "is this route public?" list to keep in sync.
- M3 adds one more link: `require_role("admin")` will depend on `CurrentUserDep`.
- `get_current_user` reads the database so a deleted user is locked out at once. When a route only needs the ids, `TokenClaimsDep` alone skips that query.
- `WWW-Authenticate: Bearer` is what the HTTP standard asks a `401` to carry.

> **NestJS analogy:** `CurrentUserDep` is an `AuthGuard` and a `@CurrentUser()` decorator in one.

### Step 13 — `app/modules/auth/router.py`

```python
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import SessionDep, SettingsDep
from app.core.config import Settings
from app.core.errors import ConflictError, InvalidCredentialsError, InvalidTokenError
from app.modules.auth.deps import CurrentUserDep
from app.modules.auth.repository import RefreshTokenRepository
from app.modules.auth.schemas import RegisterRequest, TokenResponse
from app.modules.auth.service import AuthService, IssuedTokens
from app.modules.tenants.repository import TenantRepository
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import UserRead

REFRESH_COOKIE = "refresh_token"
REFRESH_COOKIE_PATH = "/auth"

router = APIRouter(prefix="/auth", tags=["auth"])


async def get_auth_service(session: SessionDep, settings: SettingsDep) -> AuthService:
    return AuthService(
        users=UserRepository(session),
        tenants=TenantRepository(session),
        refresh_tokens=RefreshTokenRepository(session),
        settings=settings,
    )


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]


def _set_refresh_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=settings.refresh_token_ttl_days * 24 * 60 * 60,
        path=REFRESH_COOKIE_PATH,
        secure=settings.refresh_cookie_secure,
        httponly=True,
        samesite="lax",
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    # A browser only removes a cookie when name and path match the ones it was set with.
    response.delete_cookie(
        REFRESH_COOKIE,
        path=REFRESH_COOKIE_PATH,
        secure=settings.refresh_cookie_secure,
        httponly=True,
        samesite="lax",
    )


def _token_response(response: Response, tokens: IssuedTokens, settings: Settings) -> TokenResponse:
    _set_refresh_cookie(response, tokens.refresh_token, settings)
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(
        access_token=tokens.access_token, expires_in=settings.access_token_ttl_seconds
    )


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(data: RegisterRequest, service: AuthServiceDep) -> UserRead:
    """Create a workspace and its admin. Log in afterwards with POST /auth/token."""
    try:
        user = await service.register(data)
    except ConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return UserRead.model_validate(user)


@router.post("/token")
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    service: AuthServiceDep,
    settings: SettingsDep,
    response: Response,
) -> TokenResponse:
    """OAuth2 password login. The form field is called `username`; Folio puts the email there."""
    try:
        tokens = await service.login(form.username, form.password)
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    return _token_response(response, tokens, settings)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    service: AuthServiceDep,
    settings: SettingsDep,
    response: Response,
    refresh_token: RefreshCookie = None,
) -> TokenResponse | JSONResponse:
    """Swap the refresh cookie for a new access token and a new refresh cookie."""
    try:
        if refresh_token is None:
            raise InvalidTokenError("no refresh token")
        tokens = await service.refresh(refresh_token)
    except InvalidTokenError:
        # Return, don't raise. An exception would make get_session roll back, undoing the
        # family revocation, and would drop the Set-Cookie header that clears the cookie.
        failure = JSONResponse(
            {"detail": "Could not refresh the session"}, status.HTTP_401_UNAUTHORIZED
        )
        _clear_refresh_cookie(failure, settings)
        return failure
    return _token_response(response, tokens, settings)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    service: AuthServiceDep,
    settings: SettingsDep,
    response: Response,
    refresh_token: RefreshCookie = None,
) -> None:
    """End this login: revoke the token family and clear the cookie. Always succeeds."""
    if refresh_token is not None:
        await service.logout(refresh_token)
    _clear_refresh_cookie(response, settings)


@router.get("/me")
async def me(user: CurrentUserDep) -> UserRead:
    return UserRead.model_validate(user)
```

**The cookie, attribute by attribute:**

| Attribute | What it does |
| --- | --- |
| `HttpOnly` | JavaScript, and so an XSS attack, can't read the token |
| `Secure` | it's never sent over plain HTTP (except to localhost) |
| `SameSite=Lax` | another website can't make the browser POST to `/auth/refresh` with your cookie (CSRF) |
| `Path=/auth` | it isn't sent with every other API request |
| `Max-Age` | the login survives closing the browser |

**Why the cookie works across ports.** `localhost:3000` and `localhost:8000` are different *origins* (so CORS applies) but the same *site* (so `SameSite=Lax` allows the cookie). Ports don't count for sites. `127.0.0.1` is a different site from `localhost`, so always open the app as `http://localhost:3000`.

**The trap in `refresh`: return the 401, don't raise it.** `get_session` commits when the endpoint returns and rolls back when it raises. On reuse, the service has just run `UPDATE … SET revoked_at`. Raise an `HTTPException` here and:

1. the rollback undoes the revocation, so the family stays alive;
2. the `Set-Cookie` that clears the cookie is lost, because an `HTTPException` builds a fresh response.

The API would still answer `401`, so everything would *look* right. Returning a `JSONResponse` commits the change and keeps the header. Step 19 has you break this on purpose.

`response_model=TokenResponse` is spelled out because the function can now also return a plain `JSONResponse`, and the OpenAPI schema should describe the success case.

`Cache-Control: no-store` keeps tokens out of caches.

### Step 14 — Wire it up and lock the M1 routes

`app/api/router.py`:

```python
from fastapi import APIRouter

from app.api import health
from app.modules.auth.router import router as auth_router
from app.modules.tenants.router import router as tenants_router
from app.modules.users.router import router as users_router

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth_router)
api_router.include_router(tenants_router)
api_router.include_router(users_router)
```

`app/modules/tenants/router.py`: the `POST` is gone, and the router asks for a user.

```python
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import SessionDep
from app.core.errors import NotFoundError
from app.modules.auth.deps import get_current_user
from app.modules.tenants.repository import TenantRepository
from app.modules.tenants.schemas import TenantRead
from app.modules.tenants.service import TenantService

# Every route here needs a logged-in user. M3 adds "and it must be your own workspace".
router = APIRouter(prefix="/tenants", tags=["tenants"], dependencies=[Depends(get_current_user)])


async def get_tenant_service(session: SessionDep) -> TenantService:
    return TenantService(TenantRepository(session))


TenantServiceDep = Annotated[TenantService, Depends(get_tenant_service)]


@router.get("/{tenant_id}")
async def get_tenant(tenant_id: uuid.UUID, service: TenantServiceDep) -> TenantRead:
    try:
        tenant = await service.get(tenant_id)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return TenantRead.model_validate(tenant)
```

`app/modules/users/router.py`:

```python
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import SessionDep
from app.core.errors import NotFoundError
from app.modules.auth.deps import get_current_user
from app.modules.tenants.repository import TenantRepository
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import UserRead
from app.modules.users.service import UserService

# Every route here needs a logged-in user. M3 adds "and it must be your own workspace".
router = APIRouter(tags=["users"], dependencies=[Depends(get_current_user)])


async def get_user_service(session: SessionDep) -> UserService:
    return UserService(UserRepository(session), TenantRepository(session))


UserServiceDep = Annotated[UserService, Depends(get_user_service)]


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

`dependencies=[Depends(get_current_user)]` on the router runs the check for every route in it, including ones you add later, without handing the user to the function.

Then delete the code nothing calls any more: `TenantService.create` in `tenants/service.py`, `TenantCreate` in `tenants/schemas.py`, and the imports ruff now flags. Keep `UserService.create` and `UserCreate`: `register` uses them, and M3's invites can too.

```bash
uv run ruff check . && uv run mypy
# Success: no issues found in 33 source files
```

The M1 tests for tenants and users fail now, because they use the deleted routes. Part E fixes them.

### Step 15 — Drive it with curl

```bash
uv run fastapi dev app/main.py
```

In a second terminal, at the repo root:

```bash
B=http://localhost:8000

# register
curl -s -w ' -> %{http_code}\n' $B/auth/register -H 'Content-Type: application/json' \
  -d '{"workspace_name":"Acme","email":"ada@example.com","password":"correct-horse"}'
# {"id":"d82a...","tenant_id":"6987...","email":"ada@example.com","role":"admin","tier":"free",...} -> 201
```

If you get a `409`, that email is left over from M1. Use another, or run `make db-reset` (it deletes your local data).

```bash
# log in: a form, not JSON. -c saves cookies to a file, -i shows the headers
curl -s -i -c /tmp/folio-jar $B/auth/token -d username=ada@example.com -d password=correct-horse
# set-cookie: refresh_token=NteF...; HttpOnly; Max-Age=2592000; Path=/auth; SameSite=lax; Secure
# cache-control: no-store
# {"access_token":"eyJ...","token_type":"bearer","expires_in":900}

# use the access token (needs jq: brew install jq)
AT=$(curl -s $B/auth/token -d username=ada@example.com -d password=correct-horse | jq -r .access_token)
curl -s -H "Authorization: Bearer $AT" $B/auth/me
curl -s -w ' -> %{http_code}\n' $B/auth/me
# {"detail":"Not authenticated"} -> 401

# read the payload without any key: signed is not encrypted
python3 -c 'import sys,base64; p=sys.argv[1].split(".")[1]; print(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)).decode())' "$AT"
# {"sub":"d82a...","tenant_id":"6987...","role":"admin","tier":"free","jti":"f820...","iat":...,"exp":...}
```

**Try on purpose: be the thief.** Predict each status code before you run it.

```bash
OLD=$(awk '/refresh_token/{print $7}' /tmp/folio-jar)                    # the thief copies the cookie
curl -s -o /dev/null -w '%{http_code}\n' -X POST -b /tmp/folio-jar -c /tmp/folio-jar $B/auth/refresh
NEW=$(awk '/refresh_token/{print $7}' /tmp/folio-jar)                    # the user now has a new one
curl -s -o /dev/null -w '%{http_code}\n' -X POST -H "Cookie: refresh_token=$OLD" $B/auth/refresh
curl -s -o /dev/null -w '%{http_code}\n' -X POST -H "Cookie: refresh_token=$NEW" $B/auth/refresh
```

<details>
<summary>Answer</summary>

`200`, `401`, `401`. The replay of the old token killed the user's new one too. The API log says `refresh token reuse: revoked family …`.

</details>

**Try on purpose: a race.** Send the same token twice at once:

```bash
T=$(curl -s -i $B/auth/token -d username=ada@example.com -d password=correct-horse \
  | sed -n 's/.*refresh_token=\([^;]*\);.*/\1/p')
for i in 1 2; do
  curl -s -o /dev/null -w '%{http_code}\n' -X POST -H "Cookie: refresh_token=$T" $B/auth/refresh &
done; wait
# 200
# 401
```

Exactly one wins: that's `FOR UPDATE`. But the loser counted as *reuse*, so the winner's new token is dead as well. An honest browser that refreshes twice in parallel logs itself out. Remember this in step 22.

Look at the rows, then delete the cookie file:

```bash
docker compose exec postgres psql -U folio -d folio -c \
  "select left(family_id::text, 8) family, left(token_hash, 8) hash, revoked_at is not null revoked from refresh_tokens order by created_at"
rm /tmp/folio-jar
```

Finally, open <http://localhost:8000/docs>, click **Authorize**, and log in with the email as the username. `OAuth2PasswordBearer(tokenUrl=…)` is what put that button there.

---

## Part E — Tests

### Step 16 — Per-test rollback: `tests/conftest.py`

```python
from collections.abc import AsyncIterator, Iterator

import pytest
from alembic import command
from alembic.config import Config
from asgi_lifespan import LifespanManager
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy.ext.asyncio import async_sessionmaker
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
async def app(settings: Settings) -> AsyncIterator[FastAPI]:
    """The app with its lifespan running, inside one transaction that is always rolled back."""
    app = create_app(settings)
    async with LifespanManager(app), app.state.engine.connect() as conn:
        transaction = await conn.begin()
        # Every session now shares this connection. A session's commit() only releases a
        # SAVEPOINT, so requests see each other's data but nothing outlives the test.
        app.state.sessionmaker = async_sessionmaker(
            conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        yield app
        await transaction.rollback()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    # https: the cookie jar, like a browser, only sends Secure cookies over TLS.
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="https://testserver") as ac:
        yield ac


PASSWORD = "correct-horse"


async def register(
    client: AsyncClient, email: str = "ada@example.com", workspace: str = "Acme"
) -> dict[str, str]:
    """Create a workspace with one admin and return the user as JSON."""
    response = await client.post(
        "/auth/register",
        json={"workspace_name": workspace, "email": email, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    user: dict[str, str] = response.json()
    return user


async def login(
    client: AsyncClient, email: str = "ada@example.com", password: str = PASSWORD
) -> Response:
    """`data=` sends a form, `json=` would send JSON. OAuth2 password login is a form."""
    return await client.post("/auth/token", data={"username": email, "password": password})


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def user(client: AsyncClient) -> dict[str, str]:
    return await register(client)


@pytest.fixture
async def auth_client(client: AsyncClient, user: dict[str, str]) -> AsyncClient:
    """The same client, logged in as `user`."""
    response = await login(client, user["email"])
    client.headers.update(bearer(response.json()["access_token"]))
    return client
```

**How the rollback works.** M1 let each test commit and then truncated the tables. Now the whole test runs inside one transaction that never commits:

```text
 BEGIN                                               ← the app fixture
   SAVEPOINT  request 1: INSERT …  RELEASE           ← get_session "commits"
   SAVEPOINT  request 2: SELECT …  RELEASE           ← sees request 1's rows
   SAVEPOINT  request 3: INSERT …  ROLLBACK TO       ← a failed request undoes only itself
 ROLLBACK                                            ← nothing ever happened
```

`join_transaction_mode="create_savepoint"` is what turns a session's `commit()` into `RELEASE SAVEPOINT`. The app code doesn't change: `get_session` reads `app.state.sessionmaker`, and the fixture swaps that. You also no longer maintain a list of tables to truncate.

Three consequences to know about:

- **`now()` stands still.** In Postgres it returns the time the *transaction* began, so every row in a test has the same `created_at`. Don't assert on their order. It's also one reason the service compares expiry with Python's clock.
- **No parallel requests in a test.** All sessions share one connection, so the savepoints of two requests under `asyncio.gather` get tangled (`savepoint "sa_savepoint_4" does not exist`). That's why you tested the race with curl.
- **`base_url` is `https`.** httpx honours the `Secure` flag and won't send the cookie to `http://testserver`.

`user` and `auth_client` build on `client`, so a test states what it needs by naming a fixture. `auth_client` is the same object as `client`, now with a header, so don't ask for both and expect one to be anonymous.

### Step 17 — `tests/test_auth.py`

```python
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import delete, func, select, update

from app.core.config import Settings
from app.core.security import create_access_token, hash_refresh_token
from app.models import RefreshToken, Tenant, User
from tests.conftest import PASSWORD, bearer, login, register

pytestmark = pytest.mark.anyio

COOKIE = "refresh_token"


async def refresh_with(client: AsyncClient, token: str) -> Response:
    """Present exactly this refresh token, whatever the cookie jar holds."""
    client.cookies.clear()
    return await client.post("/auth/refresh", headers={"Cookie": f"{COOKIE}={token}"})


# ---------- register ----------


async def test_register_creates_a_workspace_and_its_admin(client: AsyncClient) -> None:
    user = await register(client, email="Ada@Example.com")

    assert user["email"] == "ada@example.com"
    assert user["role"] == "admin"
    assert user["tier"] == "free"
    assert "hashed_password" not in user


async def test_duplicate_email_is_409_and_leaves_no_workspace(
    app: FastAPI, client: AsyncClient
) -> None:
    await register(client, workspace="Acme")

    response = await client.post(
        "/auth/register",
        json={"workspace_name": "Second", "email": "ada@example.com", "password": PASSWORD},
    )

    assert response.status_code == 409
    async with app.state.sessionmaker() as session:
        names = (await session.scalars(select(Tenant.name))).all()
    assert names == ["Acme"]  # the "Second" INSERT was rolled back with the failed user


async def test_register_validates_its_input(client: AsyncClient) -> None:
    response = await client.post(
        "/auth/register", json={"workspace_name": "", "email": "nope", "password": "short"}
    )

    assert response.status_code == 422
    fields = {error["loc"][-1] for error in response.json()["detail"]}
    assert fields == {"workspace_name", "email", "password"}


# ---------- login ----------


@pytest.mark.usefixtures("user")
async def test_login_returns_an_access_token_and_a_locked_down_cookie(client: AsyncClient) -> None:
    response = await login(client)

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 900
    assert COOKIE not in body  # JavaScript never sees the refresh token
    cookie = response.headers["set-cookie"]
    for attribute in ("HttpOnly", "Secure", "SameSite=lax", "Path=/auth", "Max-Age=2592000"):
        assert attribute in cookie


@pytest.mark.usefixtures("user")
async def test_only_the_hash_of_the_refresh_token_is_stored(
    app: FastAPI, client: AsyncClient
) -> None:
    raw = (await login(client)).cookies[COOKIE]

    async with app.state.sessionmaker() as session:
        stored = (await session.scalars(select(RefreshToken.token_hash))).one()
    assert stored != raw
    assert stored == hash_refresh_token(raw)


@pytest.mark.usefixtures("user")
async def test_wrong_password_and_unknown_email_look_the_same(client: AsyncClient) -> None:
    wrong_password = await login(client, password="wrong-horse")
    unknown_email = await login(client, email="nobody@example.com")

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()
    assert "set-cookie" not in wrong_password.headers


# ---------- access token ----------


async def test_me_returns_the_logged_in_user(
    auth_client: AsyncClient, user: dict[str, str]
) -> None:
    response = await auth_client.get("/auth/me")

    assert response.status_code == 200
    assert response.json() == user


async def test_me_without_a_token_is_401(client: AsyncClient) -> None:
    response = await client.get("/auth/me")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


async def test_expired_access_token_is_401(
    client: AsyncClient, user: dict[str, str], settings: Settings
) -> None:
    expired = create_access_token(
        user_id=uuid.UUID(user["id"]),
        tenant_id=uuid.UUID(user["tenant_id"]),
        role="admin",
        tier="free",
        secret=settings.jwt_secret.get_secret_value(),
        ttl=timedelta(seconds=-1),
    )

    response = await client.get("/auth/me", headers=bearer(expired))

    assert response.status_code == 401


async def test_token_of_a_deleted_user_is_401(app: FastAPI, auth_client: AsyncClient) -> None:
    async with app.state.sessionmaker() as session:
        await session.execute(delete(User))
        await session.commit()

    response = await auth_client.get("/auth/me")

    assert response.status_code == 401


# ---------- refresh ----------


@pytest.mark.usefixtures("user")
async def test_refresh_rotates_the_cookie_and_returns_a_working_token(client: AsyncClient) -> None:
    first = (await login(client)).cookies[COOKIE]

    response = await client.post("/auth/refresh")  # the client's cookie jar sends the cookie

    assert response.status_code == 200
    assert response.cookies[COOKIE] != first
    me = await client.get("/auth/me", headers=bearer(response.json()["access_token"]))
    assert me.status_code == 200


@pytest.mark.usefixtures("user")
async def test_reusing_a_refresh_token_revokes_the_whole_family(
    app: FastAPI, client: AsyncClient
) -> None:
    stolen = (await login(client)).cookies[COOKIE]
    current = (await refresh_with(client, stolen)).cookies[COOKIE]

    replay = await refresh_with(client, stolen)
    after = await refresh_with(client, current)

    assert replay.status_code == 401
    assert after.status_code == 401  # even the newest token of that login is dead
    async with app.state.sessionmaker() as session:
        alive = await session.scalar(
            select(func.count()).select_from(RefreshToken).where(RefreshToken.revoked_at.is_(None))
        )
    assert alive == 0


@pytest.mark.usefixtures("user")
async def test_reuse_does_not_touch_other_logins(client: AsyncClient) -> None:
    laptop = (await login(client)).cookies[COOKIE]
    phone = (await login(client)).cookies[COOKIE]
    await refresh_with(client, laptop)
    await refresh_with(client, laptop)  # reuse: the laptop family is revoked

    response = await refresh_with(client, phone)

    assert response.status_code == 200


@pytest.mark.usefixtures("user")
async def test_expired_refresh_token_is_401(app: FastAPI, client: AsyncClient) -> None:
    await login(client)
    async with app.state.sessionmaker() as session:
        await session.execute(
            update(RefreshToken).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await session.commit()

    response = await client.post("/auth/refresh")

    assert response.status_code == 401


async def test_refresh_without_or_with_an_unknown_cookie_is_401(client: AsyncClient) -> None:
    missing = await client.post("/auth/refresh")
    unknown = await refresh_with(client, "made-up")

    assert missing.status_code == unknown.status_code == 401
    assert "Max-Age=0" in unknown.headers["set-cookie"]  # the useless cookie is cleared


# ---------- logout ----------


@pytest.mark.usefixtures("user")
async def test_logout_revokes_the_family_and_clears_the_cookie(client: AsyncClient) -> None:
    token = (await login(client)).cookies[COOKIE]

    response = await client.post("/auth/logout")

    assert response.status_code == 204
    assert COOKIE not in client.cookies
    assert (await refresh_with(client, token)).status_code == 401


async def test_logout_without_a_session_still_succeeds(client: AsyncClient) -> None:
    assert (await client.post("/auth/logout")).status_code == 204
```

- `test_expired_access_token_is_401` creates a token that expired a second ago. No sleeping, no mocked clock.
- `test_expired_refresh_token_is_401` moves `expires_at` in the database instead, because that's where the truth is.
- `refresh_with` ignores the cookie jar and sends a token of your choice, like the thief did.
- `usefixtures("user")` runs a fixture whose value the test doesn't need.

### Step 18 — Update the M1 tests

`tests/test_tenants.py`:

```python
import uuid

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.anyio


async def test_get_tenant(auth_client: AsyncClient, user: dict[str, str]) -> None:
    response = await auth_client.get(f"/tenants/{user['tenant_id']}")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == user["tenant_id"]
    assert body["name"] == "Acme"
    assert body["created_at"]  # filled in by Postgres, returned by the flush


async def test_unknown_tenant_is_404(auth_client: AsyncClient) -> None:
    response = await auth_client.get(f"/tenants/{uuid.uuid4()}")

    assert response.status_code == 404


async def test_tenant_routes_need_a_login(client: AsyncClient, user: dict[str, str]) -> None:
    response = await client.get(f"/tenants/{user['tenant_id']}")

    assert response.status_code == 401
```

`tests/test_users.py`:

```python
import uuid

import pytest
from httpx import AsyncClient

from tests.conftest import register

pytestmark = pytest.mark.anyio


async def test_get_user_by_id(auth_client: AsyncClient, user: dict[str, str]) -> None:
    response = await auth_client.get(f"/users/{user['id']}")

    assert response.status_code == 200
    assert response.json() == user


async def test_unknown_user_is_404(auth_client: AsyncClient) -> None:
    response = await auth_client.get(f"/users/{uuid.uuid4()}")

    assert response.status_code == 404


async def test_list_users_only_returns_that_tenants_users(
    auth_client: AsyncClient, user: dict[str, str]
) -> None:
    await register(auth_client, email="g@globex.example", workspace="Globex")

    response = await auth_client.get(f"/tenants/{user['tenant_id']}/users")

    assert response.status_code == 200
    assert [u["email"] for u in response.json()] == ["ada@example.com"]


@pytest.mark.parametrize("path", ["/users/{id}", "/tenants/{tenant_id}/users"])
async def test_user_routes_need_a_login(
    client: AsyncClient, user: dict[str, str], path: str
) -> None:
    response = await client.get(path.format(**user))

    assert response.status_code == 401
```

In `tests/test_migrations.py`, add `"refresh_tokens"` to both sets of expected tables:

```python
    assert {"tenants", "users", "refresh_tokens", "alembic_version"} <= tables
    ...
    assert {"tenants", "users", "refresh_tokens"} <= tables
```

In `tests/test_settings.py`, add:

```python
@pytest.mark.parametrize("environment", ["dev", "prod"])
def test_default_jwt_secret_is_refused_when_deployed(environment: str) -> None:
    with pytest.raises(ValueError, match="JWT_SECRET must be set"):
        Settings(_env_file=None, environment=environment)


def test_short_jwt_secret_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least 32"):
        Settings(_env_file=None, jwt_secret="too-short")
```

```bash
uv run ruff check . && uv run ruff format . && uv run mypy && uv run pytest -q
# 52 passed in 3.7s
```

This is the first "Done when".

### Step 19 — Break it on purpose

A security test is only worth something if it fails when the protection is gone. Do each of these, read the failure, and revert.

| Change | What fails |
| --- | --- |
| In `refresh` (router), replace `return failure` with `raise HTTPException(401, "…")` | `test_reusing_a_refresh_token_revokes_the_whole_family` (`assert 200 == 401`: the family survived) and the cleared-cookie test (`KeyError: 'set-cookie'`) |
| In `conftest.py`, change `https://testserver` to `http://` | the refresh and logout tests that rely on the cookie jar |
| In `conftest.py`, change `transaction.rollback()` to `commit()` | nearly every test in `test_auth.py` after the first: `ada@example.com` already exists |

The first row matters most. The replay still answered `401`; only the *second* assertion, about the newest token, caught the bug.

---

## Part F — The Next.js side

### Step 20 — Regenerate the contract

```bash
cd .. && make openapi
cd nextjs-frontend && pnpm typecheck
```

`schema.d.ts` now knows the `/auth/*` routes. All commands from here on run in `nextjs-frontend/`.

> Your `AGENTS.md` says to check the docs bundled with your Next.js version. The ones behind this part are in `node_modules/next/dist/docs/app/guides/`: `authentication.md`, `single-page-applications.md` and `preserving-ui-state.md`. The authentication guide keeps the session in Next.js's own server. Folio's session lives in FastAPI, so the browser talks to the API directly.

### Step 21 — A client that sends cookies

`lib/api/config.ts`:

```ts
export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000'
```

`lib/auth/auth-api.ts`:

```ts
import createClient from 'openapi-fetch'

import { API_BASE_URL } from '@/lib/api/config'
import type { paths } from '@/lib/api/schema'

/**
 * Client for /auth/token, /auth/refresh and /auth/logout: the calls that set or send the
 * refresh cookie. The API is another origin, so without `credentials: 'include'` the
 * browser would neither store the cookie nor send it back.
 */
export const authApi = createClient<paths>({
  baseUrl: API_BASE_URL,
  credentials: 'include'
})
```

**`credentials: 'include'` has two jobs.** It *sends* cookies to another origin, and it lets the browser *keep* cookies from that origin's responses. Forget it on login and `Set-Cookie` is silently ignored: login seems to work, and the first refresh fails. The server must agree too: `allow_credentials=True` (you have it since M0) and an exact origin, because the browser rejects `*` when credentials are involved.

The normal `api` client doesn't include credentials. It uses the access token and has no need for the cookie.

### Step 22 — The heart of it: `lib/auth/session.ts`

```ts
import { authApi } from './auth-api'

// The access token lives in this variable and nowhere else: not localStorage, not a
// readable cookie. A page reload forgets it, and the refresh cookie gets a new one.
let accessToken: string | null = null
let refreshing: Promise<string | null> | null = null
const sessionLostListeners = new Set<() => void>()

export function setAccessToken(token: string | null) {
  accessToken = token
}

/** Called when the API refuses to refresh: the user has to log in again. */
export function onSessionLost(listener: () => void): () => void {
  sessionLostListeners.add(listener)
  return () => sessionLostListeners.delete(listener)
}

/**
 * Swap the refresh cookie for a new access token. Resolves to null when there is no
 * valid session, and rejects when the API can't be reached.
 *
 * A refresh token works once, and using it twice logs the user out. So:
 * - in one tab, callers share the same promise;
 * - across tabs, the Web Lock makes them take turns. The next tab then sends the new
 *   cookie, because tabs share cookies.
 */
export function refreshAccessToken(): Promise<string | null> {
  refreshing ??= requestNewTokenInTurn().finally(() => {
    refreshing = null
  })
  return refreshing
}

async function requestNewTokenInTurn(): Promise<string | null> {
  return await navigator.locks.request('folio-refresh', requestNewToken)
}

async function requestNewToken(): Promise<string | null> {
  const { data, response } = await authApi.POST('/auth/refresh')
  if (data) {
    accessToken = data.access_token
    return accessToken
  }
  if (response.status === 401) {
    accessToken = null
    sessionLostListeners.forEach((listener) => listener())
    return null
  }
  // 5xx: the session may be fine, so don't log the user out.
  throw new Error(`Could not refresh the session: HTTP ${response.status}`)
}

function withToken(request: Request, token: string): Request {
  request.headers.set('Authorization', `Bearer ${token}`)
  return request
}

/** `fetch` plus the access token, and one silent refresh and retry on 401. */
export async function authFetch(request: Request): Promise<Response> {
  const sentToken = accessToken
  if (sentToken === null) return fetch(request)

  // A request body can be read only once, so copy the request before sending it.
  const retry = request.clone()
  const response = await fetch(withToken(request, sentToken))
  if (response.status !== 401) return response

  // Another call may have refreshed while this one was in flight; then use its token.
  const newToken =
    accessToken !== sentToken ? accessToken : await refreshAccessToken()
  return newToken === null ? response : fetch(withToken(retry, newToken))
}
```

And `lib/api/clients.ts` now uses it:

```ts
import createClient from 'openapi-fetch'

import { authFetch } from '@/lib/auth/session'

import { API_BASE_URL } from './config'
import type { paths } from './schema'

/**
 * Typed client for the Folio API.
 *
 * `paths` is generated from FastAPI's OpenAPI schema (`pnpm generate:api`),
 * so every URL, parameter and response body here is checked by TypeScript.
 * `authFetch` adds the access token and refreshes it when it expires.
 */
export const api = createClient<paths>({
  baseUrl: API_BASE_URL,
  fetch: authFetch
})
```

**Why not localStorage?** Any script on your page can read it, including one injected through an XSS hole or a bad npm package, and it can send the token away to be used from anywhere. A variable inside a module is harder to reach and disappears with the tab. It isn't a cure for XSS (a malicious script could still make calls from your page), but it can't walk off with a 30-day session.

**Why single-flight?** You saw the race in step 15: two parallel refreshes look like theft. A page that fires three requests just after expiry gets three `401`s. `refreshing ??= …` starts one refresh, and everyone awaits the same promise.

**Why the Web Lock too?** Two *tabs* have separate variables but share the cookie. `navigator.locks` makes them take turns, and by the second tab's turn the cookie has already been replaced.

**Retry once.** `authFetch` never loops: whatever the second attempt returns is the answer.

One gap remains: if the network drops the *response* to a refresh, the server has rotated but the browser still has the old cookie, and its next refresh counts as reuse. The user has to log in again. Some systems accept the previous token for a few more seconds to avoid that, at the cost of weaker detection. Folio stays strict; note it in ADR 0005.

### Step 23 — Who is logged in: `components/auth/auth-provider.tsx`

```tsx
'use client'

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode
} from 'react'

import { api } from '@/lib/api/clients'
import type { Schema } from '@/lib/api/types'
import { authApi } from '@/lib/auth/auth-api'
import {
  onSessionLost,
  refreshAccessToken,
  setAccessToken
} from '@/lib/auth/session'

type User = Schema<'UserRead'>

type AuthState =
  | { status: 'loading' }
  | { status: 'anonymous' }
  | { status: 'authenticated'; user: User }

type LoginResult = 'ok' | 'invalid-credentials' | 'error'

type AuthContextValue = {
  auth: AuthState
  login: (email: string, password: string) => Promise<LoginResult>
  logout: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

async function fetchAuthState(): Promise<AuthState> {
  const { data } = await api.GET('/auth/me')
  return data
    ? { status: 'authenticated', user: data }
    : { status: 'anonymous' }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [auth, setAuth] = useState<AuthState>({ status: 'loading' })

  // On page load there is no access token in memory. If the refresh cookie is still
  // valid, this logs the user back in without them noticing.
  useEffect(() => {
    let ignore = false

    async function restoreSession() {
      let restored: AuthState = { status: 'anonymous' }
      try {
        if ((await refreshAccessToken()) !== null) {
          restored = await fetchAuthState()
        }
      } catch {
        // API unreachable. Show the logged-out page; a reload tries again.
      }
      if (!ignore) setAuth(restored)
    }

    void restoreSession()
    const unsubscribe = onSessionLost(() => setAuth({ status: 'anonymous' }))
    return () => {
      ignore = true
      unsubscribe()
    }
  }, [])

  const login = useCallback(
    async (email: string, password: string): Promise<LoginResult> => {
      try {
        const { data, response } = await authApi.POST('/auth/token', {
          // OAuth2 password login is a form post, and the field is called `username`.
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
          body: { username: email, password, scope: '' }
        })
        if (response.status === 401) return 'invalid-credentials'
        if (!data) return 'error'
        setAccessToken(data.access_token)
        setAuth(await fetchAuthState())
        return 'ok'
      } catch {
        return 'error'
      }
    },
    []
  )

  const logout = useCallback(async () => {
    try {
      await authApi.POST('/auth/logout')
    } finally {
      setAccessToken(null)
      // A full page load, not router.push: it wipes every piece of client state,
      // including the pages Next.js keeps mounted but hidden.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.assign('/login')
    }
  }, [])

  const value = useMemo(() => ({ auth, login, logout }), [auth, login, logout])
  return <AuthContext value={value}>{children}</AuthContext>
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext)
  if (value === null)
    throw new Error('useAuth needs an <AuthProvider> above it')
  return value
}
```

- **Three states, not a boolean.** On page load you don't know yet. With only `user: null`, a logged-in user would be sent to the login page on every reload.
- **The effect runs twice in development** (React Strict Mode). Without single-flight, that alone would log you out on every reload; you'll see it happen in step 26.
- **`scope: ''`** is in the generated type because the OAuth2 form has a default for it. Setting the form `Content-Type` makes openapi-fetch encode the body as a form.
- **Logout loads a full page.** With `cacheComponents` on, Next.js keeps recently visited pages mounted but hidden, including their state. The next person to log in shouldn't inherit that. The Next.js docs recommend a full load here, so the lint rule is switched off for that one line.

`components/auth/require-auth.tsx`:

```tsx
'use client'

import { useRouter } from 'next/navigation'
import { useEffect, type ReactNode } from 'react'

import { useAuth } from './auth-provider'

/**
 * Shows its children to logged-in users and sends everyone else to /login.
 * This is user experience, not security: the API checks the token on every request.
 */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { auth } = useAuth()
  const router = useRouter()

  useEffect(() => {
    if (auth.status === 'anonymous') router.replace('/login')
  }, [auth.status, router])

  if (auth.status !== 'authenticated') {
    return <p className="p-8 text-zinc-500">Loading…</p>
  }
  return children
}
```

Anyone can change this code in their browser. That's fine: it contains no data, and the API refuses to hand any over without a token.

### Step 24 — The forms

`components/auth/form-field.tsx`:

```tsx
import { useId, type ComponentProps } from 'react'

export function FormField({
  label,
  ...input
}: { label: string } & ComponentProps<'input'>) {
  const id = useId()
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <input
        id={id}
        required
        className="w-full rounded-md border border-zinc-300 px-3 py-2"
        {...input}
      />
    </div>
  )
}
```

`components/auth/login-form.tsx`:

```tsx
'use client'

import { useRouter } from 'next/navigation'
import { useState, type SubmitEvent } from 'react'

import { useAuth } from './auth-provider'
import { FormField } from './form-field'

export function LoginForm() {
  const { login } = useAuth()
  const router = useRouter()
  const [error, setError] = useState<string | null>(null)
  const [pending, setPending] = useState(false)

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const values = new FormData(form)
    setPending(true)
    setError(null)

    const result = await login(
      String(values.get('email')),
      String(values.get('password'))
    )
    setPending(false)
    if (result === 'ok') {
      form.reset() // Next.js keeps this page mounted; don't leave the password in it.
      router.replace('/dashboard')
    } else if (result === 'invalid-credentials') {
      setError('Wrong email or password.')
    } else {
      setError('Something went wrong. Try again.')
    }
  }

  // method="post": if someone submits before React has loaded, the browser must not put
  // the password in the URL, which is what the default (GET) would do.
  return (
    <form method="post" onSubmit={handleSubmit} className="space-y-4">
      <FormField label="Email" name="email" type="email" autoComplete="email" />
      <FormField
        label="Password"
        name="password"
        type="password"
        autoComplete="current-password"
      />
      {error && (
        <p role="alert" className="text-sm text-red-600">
          {error}
        </p>
      )}
      <button
        type="submit"
        disabled={pending}
        className="w-full rounded-md bg-zinc-900 px-3 py-2 text-white disabled:opacity-50"
      >
        {pending ? 'Logging in…' : 'Log in'}
      </button>
    </form>
  )
}
```

`components/auth/register-form.tsx`:

```tsx
'use client'

import { useRouter } from 'next/navigation'
import { useState, type SubmitEvent } from 'react'

import { authApi } from '@/lib/auth/auth-api'

import { useAuth } from './auth-provider'
import { FormField } from './form-field'

async function createAccount(
  workspaceName: string,
  email: string,
  password: string
): Promise<string | null> {
  try {
    const { response } = await authApi.POST('/auth/register', {
      body: { workspace_name: workspaceName, email, password }
    })
    if (response.ok) return null
    if (response.status === 409) return 'That email is already registered.'
    if (response.status === 422) return 'Check the fields and try again.'
  } catch {
    // Network error: fall through to the generic message.
  }
  return 'Something went wrong. Try again.'
}

export function RegisterForm() {
  const { login } = useAuth()
  const router = useRouter()
  const [error, setError] = useState<string | null>(null)
  const [pending, setPending] = useState(false)

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const values = new FormData(form)
    const email = String(values.get('email'))
    const password = String(values.get('password'))
    setPending(true)
    setError(null)

    const problem = await createAccount(
      String(values.get('workspace')),
      email,
      password
    )
    if (problem !== null) {
      setPending(false)
      setError(problem)
      return
    }
    const result = await login(email, password)
    setPending(false)
    form.reset()
    router.replace(result === 'ok' ? '/dashboard' : '/login')
  }

  return (
    <form method="post" onSubmit={handleSubmit} className="space-y-4">
      <FormField label="Workspace name" name="workspace" maxLength={100} />
      <FormField label="Email" name="email" type="email" autoComplete="email" />
      <FormField
        label="Password (at least 8 characters)"
        name="password"
        type="password"
        autoComplete="new-password"
        minLength={8}
        maxLength={128}
      />
      {error && (
        <p role="alert" className="text-sm text-red-600">
          {error}
        </p>
      )}
      <button
        type="submit"
        disabled={pending}
        className="w-full rounded-md bg-zinc-900 px-3 py-2 text-white disabled:opacity-50"
      >
        {pending ? 'Creating…' : 'Create workspace'}
      </button>
    </form>
  )
}
```

- `useId`, not `id="email"`: hidden pages stay in the DOM, so the login and register forms can exist at the same time, and hard-coded ids would clash.
- `autoComplete="current-password"` and `"new-password"` tell password managers whether to fill in or to suggest.
- The error has `role="alert"`, so screen readers announce it.

### Step 25 — The pages

`app/(auth)/layout.tsx` (the parentheses make a route group: a shared layout that isn't part of the URL):

```tsx
export default function AuthLayout({
  children
}: {
  children: React.ReactNode
}) {
  return (
    <main className="mx-auto flex min-h-screen w-full max-w-sm flex-col justify-center gap-6 p-8">
      {children}
    </main>
  )
}
```

`app/(auth)/login/page.tsx`:

```tsx
import type { Metadata } from 'next'
import Link from 'next/link'

import { LoginForm } from '@/components/auth/login-form'

export const metadata: Metadata = { title: 'Log in · Folio' }

export default function LoginPage() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Log in</h1>
      <LoginForm />
      <p className="text-sm text-zinc-600">
        New here?{' '}
        <Link href="/register" className="underline">
          Create a workspace
        </Link>
      </p>
    </>
  )
}
```

`app/(auth)/register/page.tsx`:

```tsx
import type { Metadata } from 'next'
import Link from 'next/link'

import { RegisterForm } from '@/components/auth/register-form'

export const metadata: Metadata = { title: 'Create a workspace · Folio' }

export default function RegisterPage() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">
        Create a workspace
      </h1>
      <RegisterForm />
      <p className="text-sm text-zinc-600">
        Already have an account?{' '}
        <Link href="/login" className="underline">
          Log in
        </Link>
      </p>
    </>
  )
}
```

`components/dashboard.tsx`:

```tsx
'use client'

import { useState } from 'react'

import { useAuth } from '@/components/auth/auth-provider'
import { api } from '@/lib/api/clients'
import type { Schema } from '@/lib/api/types'

export function Dashboard() {
  const { auth, logout } = useAuth()
  const [members, setMembers] = useState<Schema<'UserRead'>[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  if (auth.status !== 'authenticated') return null
  const { user } = auth

  async function loadMembers() {
    setError(null)
    try {
      const { data, response } = await api.GET('/tenants/{tenant_id}/users', {
        params: { path: { tenant_id: user.tenant_id } }
      })
      if (data) setMembers(data)
      else setError(`Could not load members: HTTP ${response.status}`)
    } catch {
      setError('Could not reach the API.')
    }
  }

  return (
    <main className="mx-auto flex w-full max-w-2xl flex-col gap-6 p-8">
      <header className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Dashboard</h1>
          <p className="text-sm text-zinc-500">
            {user.email} · {user.role} · {user.tier}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void logout()}
          className="rounded-md border border-zinc-300 px-3 py-2 text-sm"
        >
          Log out
        </button>
      </header>
      <section className="space-y-3 rounded-lg border border-zinc-200 p-4">
        <button
          type="button"
          onClick={() => void loadMembers()}
          className="rounded-md bg-zinc-900 px-3 py-2 text-sm text-white"
        >
          Load members
        </button>
        {error && (
          <p role="alert" className="text-sm text-red-600">
            {error}
          </p>
        )}
        <ul className="text-sm">
          {members?.map((member) => (
            <li key={member.id}>
              {member.email} ({member.role})
            </li>
          ))}
        </ul>
      </section>
    </main>
  )
}
```

`app/dashboard/page.tsx`:

```tsx
import type { Metadata } from 'next'

import { RequireAuth } from '@/components/auth/require-auth'
import { Dashboard } from '@/components/dashboard'

export const metadata: Metadata = { title: 'Dashboard · Folio' }

export default function DashboardPage() {
  return (
    <RequireAuth>
      <Dashboard />
    </RequireAuth>
  )
}
```

`app/layout.tsx`: wrap the children in the provider.

```tsx
import type { Metadata } from 'next'
import { Geist, Geist_Mono } from 'next/font/google'
import { AuthProvider } from '@/components/auth/auth-provider'
import './globals.css'

const geistSans = Geist({
  variable: '--font-geist-sans',
  subsets: ['latin']
})

const geistMono = Geist_Mono({
  variable: '--font-geist-mono',
  subsets: ['latin']
})

export const metadata: Metadata = {
  title: 'Folio',
  description: 'RAG application to query company documents'
}

export default function RootLayout({ children }: LayoutProps<'/'>) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  )
}
```

`app/page.tsx`: add the links.

```tsx
import Link from 'next/link'

import { ApiStatus } from '@/components/api-status'

export default function Home() {
  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col justify-center gap-6 p-8">
      <h1 className="text-3xl font-semibold tracking-tight">Folio</h1>
      <p className="text-zinc-600">Chat with your documents.</p>
      <nav className="flex gap-4">
        <Link href="/login" className="underline">
          Log in
        </Link>
        <Link href="/register" className="underline">
          Create a workspace
        </Link>
      </nav>
      <section className="rounded-lg border border-zinc-200 p-4">
        <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-zinc-500">
          Backend status
        </h2>
        <ApiStatus />
      </section>
    </main>
  )
}
```

```bash
pnpm format && pnpm lint && pnpm typecheck && pnpm build
# ○ /   ○ /dashboard   ○ /login   ○ /register      all static: the Next.js server never sees a session
```

### Step 26 — Watch the silent refresh (second "Done when")

Set `ACCESS_TOKEN_TTL_SECONDS=60` in `fastapi_backend/.env`, then **restart** `make dev` (settings are read once). Open <http://localhost:3000/register> with DevTools on the **Network** tab, and filter by `Fetch/XHR`.

1. **Register.** You see `register 201`, `token 200`, `me 200`, and land on the dashboard. The `refresh 401` before them is the page asking "is there a session?" and hearing no.
2. **Look for the tokens.** In the console, `document.cookie` and `localStorage` are empty. The cookie is listed under Application → Cookies, marked HttpOnly.
3. **Wait a minute, then click "Load members".** You see:

   ```text
   GET  /tenants/…/users   401
   POST /auth/refresh      200
   GET  /tenants/…/users   200
   ```

   On the page, the list simply appears.
4. **Wait again and click twice quickly.** Two `401`s, but only **one** refresh.
5. **Reload.** `refresh 200`, and you're still logged in.
6. **Two tabs.** Open the dashboard in both, wait, and click in each. Both keep working.
7. **Log out in one tab.** In the other, once its access token has expired, "Load members" sends you to `/login`.

**Try on purpose: remove the single-flight.** In `refreshAccessToken`, replace the body with `return requestNewToken()`. Log in and reload:

```text
POST /auth/refresh 200
POST /auth/refresh 401      ← Strict Mode ran the effect twice, and the API saw a replay
→ /login
```

One reload and you're out. Revert it.

**Try on purpose: replay with curl.** Copy the cookie value from Application → Cookies, let the page refresh once, then send the old value as in step 15. Your browser session ends at its next refresh.

Set `ACCESS_TOKEN_TTL_SECONDS` back to `900`.

---

## Part G — CI, ADRs, PR, tag

### Step 27 — CI

The workflow doesn't change. The contract job checks that you committed the regenerated `openapi.json`, and the tests use the built-in secret because `ENVIRONMENT` isn't `dev` or `prod`.

```bash
cd ..
make check
git add -A
git status              # .env must not be listed
git commit -m "m2: JWT auth with rotating refresh tokens"
git push -u origin m2
gh run watch
```

### Step 28 — Decision records

Write these in your own words.

`docs/adr/0005-rotate-refresh-tokens-in-an-httponly-cookie.md`

- **Context:** users should stay logged in for weeks, and a stolen session must be detectable and revocable. Options: one long-lived JWT; server-side sessions only; a short JWT plus a rotating refresh token.
- **Decision:** a 15-minute JWT and an opaque refresh token, hashed in Postgres, rotated on each use, with family revocation on reuse.
- **Consequences:** most requests carry a self-contained token, and a stolen refresh token is noticed when both copies get used. The client must never refresh twice in parallel, a lost response logs the user out, and logout leaves the access token valid for up to 15 minutes.
- **Revisit when:** users report surprise logouts (add a short grace period), or you need instant revocation (a `jti` denylist in Redis).

`docs/adr/0006-keep-the-access-token-in-memory.md`

- **Context:** the browser must hold the access token somewhere. Options: localStorage, a readable cookie, memory, or a Next.js server that holds the tokens for the browser.
- **Decision:** memory, restored on page load by a refresh.
- **Consequences:** there is no stored token for a script to read. Each page load costs an extra request, and Server Components can't fetch the user's data.
- **Revisit when:** you want server-rendered pages with user data.

If you write ADR 0004 from M1, add a line: tests now roll back instead of truncating.

### Step 29 — README

```markdown
## Auth

Log in with `POST /auth/token` (form: `username`, `password`). The access token (JWT, 15 min) comes
back in the body, the refresh token (30 days, single use) in an HttpOnly cookie on `/auth`.

- Protect a route with `CurrentUserDep`, or a whole router with `dependencies=[Depends(get_current_user)]`.
- `JWT_SECRET` is required when `ENVIRONMENT` is `dev` or `prod`: `openssl rand -hex 32`.
- Open the app as `http://localhost:3000`, not `127.0.0.1`: the refresh cookie needs the same site.
```

### Step 30 — PR, merge, tag

```bash
gh pr create --title "M2: authentication" --body-file - <<'EOF'
## What
- /auth/register, /token, /refresh, /logout, /me
- 15-minute JWT access tokens; rotating refresh tokens with reuse detection (new refresh_tokens table)
- M1 routes need a login; the temporary POST routes are gone
- Next.js: login, register, dashboard, silent refresh (one per tab, taking turns across tabs)
- Tests roll back per test instead of truncating
- ADR 0005, ADR 0006

## Done when
- [x] Tests: register, login, wrong password, expired token, rotation, reuse detection, logout
- [x] The web app survives an access-token expiry unnoticed
- [x] CI green

## Known gap
Any logged-in user can read any workspace by id. M3 closes this.
EOF
```

After CI is green and you've read your own diff:

```bash
gh pr merge --squash --delete-branch
git switch main && git pull
git tag -a m2 -m "M2: authentication"
git push origin m2
git diff m1 m2 --stat
```

---

## Final checklist

**Behaviour**

- [ ] Register, log in, reload and log out work in the browser.
- [ ] After expiry, one click shows `401`, `refresh 200`, `200` in the Network tab, and no error on the page.
- [ ] `document.cookie` and `localStorage` are empty while you're logged in.
- [ ] Wrong password and unknown email give the same answer.
- [ ] `GET /tenants/{id}` and `GET /users/{id}` answer `401` without a token.
- [ ] Ctrl-C logs `shutdown: … (database pool closed)`.

**Experiments**

- [ ] Thief: `200`, `401`, `401`.
- [ ] Race: one `200`, one `401`.
- [ ] `raise` instead of `return` in `refresh`: the reuse test fails. Reverted.
- [ ] Without single-flight, a reload logs you out. Reverted.
- [ ] `ACCESS_TOKEN_TTL_SECONDS` is back at 900.

**Quality gates**

- [ ] `make check` passes (52 pytest tests, more if you did the lab), and CI is green.
- [ ] `make openapi` produces no diff.
- [ ] No secret is committed; `.env.example` has `JWT_SECRET` commented out.
- [ ] ADRs 0005 and 0006 are written, and the `m2` tag is pushed.

**Can you explain…**

- [ ] why there are two tokens, and what each one is bad at?
- [ ] why passwords get Argon2 but refresh tokens get SHA-256?
- [ ] what happens, step by step, when a thief uses a stolen refresh token before the user does? And after?
- [ ] why the refresh route returns a `401` where the other routes raise one?
- [ ] the difference between same-origin and same-site, and which one CORS and `SameSite` care about?
- [ ] what a session's `commit()` does in the tests, and why `now()` doesn't move?
- [ ] why `RequireAuth` isn't a security feature?

---

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| Login works, but a reload logs you out | The cookie isn't stored or sent. Check that you use `authApi` (`credentials: 'include'`), that you opened `localhost` and not `127.0.0.1`, and, in Safari, that `REFRESH_COOKIE_SECURE=false`. |
| Randomly logged out; the API logs `refresh token reuse` | Two refreshes ran in parallel. Every refresh must go through `refreshAccessToken()`. |
| `POST /auth/token` → `422`, `username` missing | You sent JSON. It wants a form: `-d username=…` in curl, `data=` in httpx. |
| `JWT_SECRET must be set when ENVIRONMENT is dev or prod` | Set it (`openssl rand -hex 32`), or use `ENVIRONMENT=local` on your laptop. |
| `module 'jwt' has no attribute …` | Probably the wrong package. `uv remove jwt && uv add pyjwt`. |
| `relation "refresh_tokens" does not exist` | `make migrate`. |
| Autogenerate creates an empty migration | `RefreshToken` isn't imported in `app/models.py`. |
| Tests: refresh gives `401` right after a login | `base_url` must be `https://…`, or httpx holds back the `Secure` cookie. |
| Tests: `savepoint "sa_savepoint_…" does not exist` | Two requests ran in parallel over the shared test connection. Await them one by one. |
| Changing the token lifetime has no effect | Settings are cached. Restart the API. |
| Browser: CORS error on `/auth/refresh` | The exact origin, including the port, must be in `CORS_ORIGINS`. |
| Port 3000 is busy, so Next.js picked another port | That's a new origin. Free port 3000, or add the new one to `CORS_ORIGINS`. |
| `Promise<Promise<string \| null>>` type error near `navigator.locks` | TypeScript's type for `request` doesn't unwrap an async callback. Keep the `return await` in `requestNewTokenInTurn`. |

---

## Concepts you met in M2

| Concept | Where | Node/TS mental model | The twist |
| --- | --- | --- | --- |
| JWT access token | `core/security.py` | `jsonwebtoken` | signed, not encrypted; pin the algorithm |
| Opaque refresh token | `refresh_tokens` | `express-session` id | only its hash is stored |
| Rotation and reuse detection | `AuthService.refresh` | — | revoke, never delete, or you can't see a replay |
| OAuth2 password flow | `OAuth2PasswordRequestForm` | `passport-local` | a form with `username`; `/docs` gets a login button |
| Dependency chain | `auth/deps.py` | Nest guard + param decorator | a route is protected by asking for a user |
| Commit or rollback by outcome | `return failure` in `refresh` | — | raising undoes your writes |
| Row lock | `with_for_update()` | `SELECT … FOR UPDATE` in raw SQL | makes check-then-write safe |
| Timing leak | `DUMMY_PASSWORD_HASH` | the same with bcrypt | slow hashes make early returns visible |
| Same-site vs same-origin | cookie settings, CORS | same | ports matter for origins, not for sites |
| Per-test rollback | `conftest.py` | a transaction per Jest test | `commit()` becomes `RELEASE SAVEPOINT` |
| Single-flight | `refreshAccessToken` | a shared promise | comes back in M8 with a Redis lock |
| Hidden pages | `cacheComponents` | — | state outlives navigation, so logout does a full load |

**Next up: M3 · Tenancy, RBAC and API hardening.** You'll start with a test: a user from workspace B asks for something in workspace A and must get a `404`. It will fail at first. Then come `TenantContext`, `require_role("admin")`, member invites, and one error handler that replaces the `try/except` blocks in your routers.
