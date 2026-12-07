# Folio: FastAPI + Next.js + Terraform Learning Project

Dec 7, 2026 · @Gaurav Lohia

## The project

Folio is a multi-tenant "chat with your documents" app: a team uploads PDFs, asks questions, and gets answers streamed back with page citations, metered by plan. You build it in 14 milestones over about 18 weeks at 8–10 hours a week, and every milestone ends with a working, tested system.

**What the finished product does**

- Users sign up into a workspace (the tenant), log in with JWTs, and sit on a Free or Pro tier.
- A PDF goes from the browser straight to S3 through a presigned URL. The API answers `202 Accepted` with a `job_id`, and a Celery worker parses, chunks and embeds it into pgvector.
- A question is embedded, matched to the 3 closest chunks by cosine similarity, and answered token by token over Server-Sent Events with `[p. 12]` style citations.
- The same question on the same document is served from Redis with zero LLM tokens. Free users get 5 messages a minute, Pro users 50.
- Every request is traced, and each workspace can see its token spend.
- It runs locally with one `docker compose up`, and on AWS (ECS Fargate, RDS, ElastiCache, S3) from `terraform apply`, deployed by GitHub Actions.

**Where it fits your AI roadmap.** Folio is the production plumbing that PolicyPilot (your RAG capstone) needs, so PolicyPilot can be built on top of it and spend its weeks on retrieval quality. M0 also produces your Phase 0 repo template (uv, Python 3.13, ruff, mypy, pytest, pre-commit).

**How to work through it**

1. One milestone = one branch and PR, tagged `m0`, `m1`, … so you can diff your own progress.
2. A milestone is done when its "Done when" checks pass and CI is green. Tests are written inside each milestone, never saved for the end.
3. Each time you choose between two options (Celery vs ARQ, NAT gateway vs public subnets), write a five-line decision record in `docs/adr/`.
4. AWS appears early but small: one S3 bucket in Phase 2. The full stack arrives in Phase 3 and is destroyed whenever you stop working.

## Architecture

The browser reaches two services through one load balancer, uploads go straight to S3, and everything slow runs in a Celery worker.

&#91;embedded content: Folio on AWS · 3 ECS services, 3 managed stores, 1 external LLM\]

Locally, docker-compose runs the same web, api, worker, Postgres and Redis containers; only S3 is a real AWS bucket, from M4 onward.

## Stack and repo layout

The backend is Python 3.13, FastAPI and async SQLAlchemy 2.0; the frontend is Next.js 16 (App Router); infra is Terraform on AWS, all in one monorepo.

| Layer | Choice | Note |
| --- | --- | --- |
| Packages and envs | uv | `uv run` replaces activating venvs; `uv.lock` is your lockfile |
| Lint, format, types | ruff, mypy | mypy strict on `app/` |
| API | FastAPI (`fastapi[standard]`), Pydantic v2, pydantic-settings |  |
| Database | PostgreSQL 17 + pgvector, SQLAlchemy 2.0 async (asyncpg), Alembic | worker uses a sync engine (psycopg 3) |
| Auth | PyJWT, `pwdlib[argon2]` | what the FastAPI docs use today |
| Queue | Celery with Redis as broker |  |
| Cache and rate limits | Redis (redis-py asyncio) | ElastiCache on AWS |
| Embeddings | small local model, e.g. `BAAI/bge-small-en-v1.5` (384 dims), via sentence-transformers or fastembed | behind an `Embedder` interface so a hosted API can swap in |
| LLM | any hosted chat model with streaming (e.g. Claude via the Anthropic SDK) | behind an `LLMClient` interface, with a `FakeLLM` for tests |
| PDF parsing | pypdf | BSD licence; PyMuPDF is faster but AGPL |
| Tests | pytest, anyio, httpx `AsyncClient` + `ASGITransport`, testcontainers, asgi-lifespan | real Postgres with pgvector in tests, not SQLite |
| Observability | structlog, OpenTelemetry, Langfuse |  |
| Frontend | Next.js 16, TypeScript, openapi-typescript + openapi-fetch | types generated from FastAPI's `/openapi.json` |
| Infra | Terraform, AWS (VPC, ECR, ECS Fargate, ALB, RDS, ElastiCache, S3, Secrets Manager, CloudWatch, Route 53, ACM) | GitHub Actions deploys through OIDC |

```text
folio/
├── apps/
│   ├── api/
│   │   ├── app/
│   │   │   ├── main.py          # create_app(), lifespan, middleware
│   │   │   ├── core/            # Settings, db engine, security, logging, redis
│   │   │   ├── api/             # router aggregation, deps.py, health.py
│   │   │   ├── modules/         # one package per domain
│   │   │   │   ├── auth/        # router.py service.py repository.py schemas.py models.py
│   │   │   │   ├── tenants/
│   │   │   │   ├── documents/
│   │   │   │   ├── chat/
│   │   │   │   └── usage/
│   │   │   ├── ai/              # embedder.py, llm.py, chunking.py, prompts/
│   │   │   └── worker/          # celery_app.py, tasks.py
│   │   ├── alembic/
│   │   ├── tests/
│   │   ├── pyproject.toml
│   │   └── Dockerfile
│   └── web/                     # Next.js 16 app
├── infra/
│   ├── bootstrap/               # state bucket, applied once with local state
│   ├── modules/                 # network, database, cache, storage, ecs-service, ci-oidc
│   └── envs/dev/                # root module wiring the modules together
├── docs/adr/
├── docker-compose.yml
└── .github/workflows/
```

This is the brief's `/api`, `/core`, `/services`, `/models` split, grouped by domain so each feature lives in one folder. The layer rules:

- **Routers** handle HTTP only: parse input, call a service, map domain errors to status codes.
- **Services** hold business rules and never import FastAPI.
- **Repositories** are the only code that builds queries.
- **Schemas** are Pydantic DTOs; **models** are SQLAlchemy tables. A route never returns an ORM object.

**Node/TS to Python, side by side**

| In Node/TS you use | In Folio you use | Watch out for |
| --- | --- | --- |
| pnpm, `package.json` | uv, `pyproject.toml` | scripts live in a `Makefile` or `[tool.*]` sections, not `scripts` |
| ESLint + Prettier, tsc | ruff, mypy | type hints are not checked at runtime; Pydantic is where validation happens |
| Express / NestJS | FastAPI | Nest's DI container ≈ `Depends`, resolved per request with no container |
| Zod | Pydantic v2 | `model_validate`, `model_dump`; `from_attributes=True` to read ORM objects |
| dotenv + env schema | pydantic-settings | one `Settings` class behind a cached `get_settings()` |
| Prisma / Drizzle + migrate | SQLAlchemy 2.0 + Alembic | autogenerate misses extensions and renames: read every migration |
| BullMQ | Celery | tasks are sync functions, so the worker uses a sync DB session |
| Jest / Vitest + supertest | pytest + httpx `AsyncClient` | fixtures replace `beforeEach`; `app.dependency_overrides` replaces module mocks |
| event loop + libuv threadpool | asyncio loop + AnyIO threadpool | one blocking call inside `async def` stalls every request on that process |
| pm2 / cluster mode | `uvicorn --workers`, or one process per container | covered in M9 |

## Milestone map

Fourteen milestones in three phases take about 18 weeks, and each phase ends in a gate you pass before starting the next.

&#91;embedded content: Milestone map · 3 phases, 14 milestones, 3 gates\]

Read each column top to bottom; the detail for every milestone follows in the phase sections below.

## Phase 1 — Foundations (weeks 1–5, local only)

Phase 1 ends with a layered FastAPI app that has real auth, tenancy and a test suite, talking to a Next.js frontend. Nothing touches AWS yet.

### M0 · Toolchain and walking skeleton (\~1 week)

**Goal:** a FastAPI app and a Next.js app that talk to each other, with lint, types and CI green from day one.

**Topics:** project structure, pydantic-settings, lifespan (intro), CORS, health checks (intro)

**Build**

- `uv init` on Python 3.13; add `fastapi[standard]` and `pydantic-settings`; dev deps ruff, mypy, pytest, pre-commit. Save this skeleton as your reusable template repo.
- A `create_app()` factory in `main.py`; a `Settings(BaseSettings)` class read from `.env`, served through a cached `get_settings()` dependency.
- An empty `lifespan` built with `@asynccontextmanager` that logs startup and shutdown. M1 and M6 fill it in.
- `GET /healthz` (200 while the process is alive) and `GET /readyz` (a stub for now).
- `CORSMiddleware` allowing only `http://localhost:3000`.
- Next.js page that shows API status. Generate TypeScript types from `/openapi.json` with openapi-typescript and call the API through openapi-fetch.
- GitHub Actions running ruff, mypy and pytest on every push.

**Try on purpose:** remove the CORS origin and watch the browser block the call while `curl` still works. CORS is enforced by browsers, not by servers.

**Done when:** `uv run fastapi dev` plus `pnpm dev` shows "API healthy"; CI is green; renaming a response field in Python breaks the TypeScript build.

### M1 · Data layer (\~1.5 weeks)

**Goal:** Postgres with pgvector in Docker, async SQLAlchemy behind repositories, and the schema under Alembic.

**Topics:** async ORM, Alembic, dependency injection with `yield`, request/response DTOs vs models, async/await physics, docker-compose

**Build**

- `docker-compose.yml` with `pgvector/pgvector:pg17` and `redis` (Redis waits until M5).
- In the lifespan: `create_async_engine` (asyncpg) and `async_sessionmaker`, kept on `app.state`; `engine.dispose()` on shutdown.
- A `get_session()` dependency with `yield` that commits or rolls back in one place, exposed as `SessionDep = Annotated[AsyncSession, Depends(get_session)]`.
- Models `tenants` and `users` (email, hashed\_password, role, tier, tenant\_id). DTOs `UserCreate` and `UserRead`; routes never return ORM objects.
- Alembic with an async `env.py`. The first migration runs `CREATE EXTENSION IF NOT EXISTS vector` and creates tenants and users (the brief's required migration).
- Repository and service for tenants and users; routers stay thin.
- **Async physics lab:** three endpoints — `async def` with `time.sleep(2)`, `async def` with `await asyncio.sleep(2)`, and plain `def` with `time.sleep(2)`. Fire 50 concurrent requests at each with oha or hey and write down the timings.

**Done when:** `alembic upgrade head` builds an empty database and `alembic downgrade base` cleans it; you can explain the lab's three numbers (blocked loop, non-blocking await, threadpool of 40).

### M2 · Authentication (\~1.5 weeks)

**Goal:** register, log in, stay logged in through silent refresh, and log out, all from the Next.js app.

**Topics:** OAuth2 password bearer, JWT access and refresh tokens, dependency chains, testing async systems

**Build**

- Hash passwords with `pwdlib[argon2]`; sign JWTs with PyJWT.
- `POST /auth/token` takes `OAuth2PasswordRequestForm` and returns a 15-minute access JWT (`sub`, `tenant_id`, `role`, `tier`, `exp`, `jti`) in the body.
- Refresh token: a random 256-bit string, stored hashed in `refresh_tokens` (user\_id, family\_id, expires\_at, revoked\_at), set as an `HttpOnly; Secure; SameSite=Lax; Path=/auth` cookie.
- `POST /auth/refresh` rotates: the old token is revoked and a new one issued in the same family. Replaying a revoked token revokes the whole family.
- `POST /auth/logout` revokes the family and clears the cookie.
- `get_current_user`: `OAuth2PasswordBearer` → decode → load user. Later dependencies build on it.
- Next.js keeps the access token in memory (not localStorage), sends `credentials: "include"` on refresh, and retries once on 401. The cookie works because `localhost:3000` and `localhost:8000` (and later `app.` and `api.` on one domain) are the same site, even though they are different origins.
- Test harness: pytest with anyio, `httpx.AsyncClient(transport=ASGITransport(app=app))`, a Postgres testcontainer per session, and a rolled-back transaction per test. `ASGITransport` does not run the lifespan, so wrap the app in asgi-lifespan's `LifespanManager`.

**Try on purpose:** set the access token to 1 minute and watch the silent refresh in the Network tab. Then replay an old refresh token with `curl` and confirm the family is revoked.

**Done when:** tests cover register, login, wrong password, expired token, refresh rotation, reuse detection and logout (the brief's auth suite); the web app survives an access-token expiry without the user noticing.

### M3 · Tenancy, RBAC and API hardening (\~1 week)

**Goal:** no user can see another workspace's data, and roles and tiers gate endpoints.

**Topics:** role-based access control, CORS and Trusted Host middleware, dependency factories

**Build**

- Every tenant-owned table carries `tenant_id`; repositories take a `TenantContext` and always filter on it.
- Dependency factories `require_role("admin")` and `require_tier("pro")` that raise 403. A workspace admin can invite members and switch tiers (standing in for billing).
- `TrustedHostMiddleware` with your hostnames; CORS narrowed to explicit methods and headers; a security-headers middleware; a request body size cap.
- One error model: an exception handler maps domain errors (`NotFound`, `Forbidden`) to RFC 9457 problem+json.
- Stretch: Postgres row-level security keyed on a per-session `app.tenant_id` as a second wall.

**Try on purpose:** write the cross-tenant test first. A user in workspace B asks for a resource id from workspace A and must get 404, not 403, so nothing confirms it exists.

**Done when:** the cross-tenant test passes for every route; member calls to admin routes get 403; a bad `Host` header gets 400.

**Gate 1:** `alembic upgrade head` from scratch, the auth and tenancy suites green, and login with silent refresh working in the browser.

## Phase 2 — The AI core (weeks 6–12)

Phase 2 ends with the full product loop working locally: upload, ingest, ask, stream, cache. Terraform enters here with a single S3 bucket, because presigned uploads need a real one.

### M4 · Terraform foundations on AWS (\~1 week)

**Goal:** your first AWS resources, created and destroyed from code, with remote state and a budget alarm.

**Topics:** Terraform providers, resources, variables, outputs, state and modules; AWS IAM basics; S3

**Build**

- Account hygiene: an IAM Identity Center user, no root keys, no long-lived access keys; `aws sso login` for a local profile.
- `infra/bootstrap`: the state bucket (versioned, encrypted, public access blocked), applied once with local state.
- `infra/envs/dev`: an S3 backend with `use_lockfile = true`. S3-native locking is generally available since Terraform 1.11 and the DynamoDB lock table is deprecated, so skip it.
- Pin `required_version` and the AWS provider's major version; set `default_tags` (project, env) on the provider.
- An `aws_budgets_budget` that emails you at a small monthly amount.
- Your first module, `modules/storage`: the documents bucket, private and encrypted, with a lifecycle rule that clears abandoned uploads and a CORS rule allowing `POST` and `PUT` from `http://localhost:3000`.
- Habits: `terraform fmt`, `validate` and tflint before every commit; read every `plan` before `apply`.

**Try on purpose:** change a bucket setting in the console, then read the drift in `terraform plan`. Then `destroy` and `apply` again to prove it is reproducible.

**Done when:** a clean checkout runs `init` and `plan` with no changes; a test budget alert reached your inbox; the API, using your SSO profile, can sign a URL for the bucket.

### M5 · Ingestion pipeline (\~2 weeks)

**Goal:** upload a 100-page PDF from the browser; the API answers in milliseconds with 202 and a worker turns the file into searchable chunks.

**Topics:** presigned URLs, task queues, background processing, the sync/async boundary, loading models once per worker

**The flow**

1. `POST /documents` creates a `documents` row (status `awaiting_upload`) and returns a presigned POST. Its `content-length-range` condition caps file size, which a presigned PUT cannot do.
2. The browser uploads straight to S3 with a progress bar. The file never passes through FastAPI.
3. `POST /documents/{id}/complete` checks the object exists (HEAD), sets status `queued`, enqueues the Celery task, and returns `202 Accepted` with a `job_id`.
4. `GET /jobs/{job_id}` reports status and progress; after M7 you can stream it over SSE instead.
5. The worker downloads the file, parses it with pypdf keeping page numbers, chunks it (\~500 tokens, \~15% overlap), embeds in batches, bulk-inserts into `chunks (tenant_id, document_id, page, text, embedding vector(384))`, and marks the document `ready`.

**Build**

- Celery app on the Redis broker with `acks_late=True`, retries with exponential backoff, a time limit, and a `failed` status that stores the error.
- An idempotent task: delete the document's existing chunks in the same transaction that inserts new ones, so a retry never duplicates.
- A sync SQLAlchemy engine (psycopg 3) in the worker. Celery tasks are plain functions; forcing asyncpg into them fights the framework.
- Load the embedding model once per worker process (the `worker_process_init` signal), never per task.
- A migration adding `documents`, `jobs` and `chunks`.

**Try on purpose:** kill the worker mid-document, restart it, and confirm the document still ends `ready` with no duplicate chunks.

**Done when:** `/complete` responds in under 100 ms at p95; a 100-page PDF reaches `ready`; tests cover the 202 contract, and call the task function directly with fakes for S3 and the embedder.

### M6 · Retrieval with pgvector (\~1 week)

**Goal:** turn a question into its 3 most relevant chunks, fast, without blocking the event loop.

**Topics:** vector search, offloading CPU-bound inference, warming models in the lifespan

**Build**

- Load the same embedding model in the API's lifespan and warm it with one dummy encode, so the first user doesn't pay for loading.
- Embed questions with `await asyncio.to_thread(embedder.encode, q)`. This helps because the maths runs in native code that releases the GIL; pure-Python CPU work would still hold it and belongs in a process pool or the worker.
- Query with `ORDER BY embedding <=> :q LIMIT 3`, filtered by `tenant_id` and `document_id`, on an HNSW index with `vector_cosine_ops` added by migration.
- With a `WHERE` filter, an HNSW scan can return fewer than 3 rows. Learn pgvector's iterative index scans (`hnsw.iterative_scan`) or exact search for small documents.
- A debug `POST /search` returning chunks, pages and distances.
- A small evaluation set: 20 questions with the page that answers each, tracking hit@3 in a test marked `slow`.

**Try on purpose:** call `embedder.encode` directly inside `async def`, load-test with 20 concurrent users, then wrap it in `to_thread` and compare p95 and `/healthz` latency.

**Done when:** `EXPLAIN ANALYZE` shows the HNSW index in use; hit@3 is recorded in the README; `/healthz` stays fast while searches run.

### M7 · Streaming chat over SSE (\~1.5 weeks)

**Goal:** answers stream into the browser token by token with citations, and stop costing money the moment the user presses Stop.

**Topics:** `StreamingResponse` and Server-Sent Events, WebSockets (stretch), mocking LLM streams, prompt versioning

**Build**

- `POST /conversations/{id}/messages` returns `StreamingResponse(media_type="text/event-stream")` with events `citations` (chunk ids and pages), `token`, `done` (token usage, prompt version) and `error`.
- Prompt templates in `ai/prompts/` with a version id stored on every assistant message.
- An `LLMClient` protocol with `stream(messages) -> AsyncIterator[str]`: one real implementation on your provider's SDK, one `FakeLLM` yielding scripted tokens.
- Check `await request.is_disconnected()` between tokens and close the upstream stream when the client leaves.
- Do retrieval in the handler, before returning the stream. Since FastAPI 0.118 a `yield` dependency stays open until the stream ends, so a request-scoped session would hold a connection for the whole answer. Use `Depends(..., scope="function")` (0.121+) for the session, and open a short new session for the final write.
- Send an SSE comment line every 15 s so proxies and the load balancer's idle timeout don't cut long answers; set `Cache-Control: no-cache` and `X-Accel-Buffering: no`.
- Next.js reads the stream with `fetch` and a `ReadableStream` reader, because `EventSource` cannot send a POST body or an `Authorization` header. A Stop button calls `AbortController.abort()`.
- Tests override `get_llm_client` with `FakeLLM`, read the response with `client.stream("POST", ...)`, and assert event order and the saved message. CI never calls a real LLM.
- Stretch: the same chat over a WebSocket. Compare authentication, backpressure and reconnection.

**Done when:** the first token arrives in about 1.5 s locally; Stop ends the upstream call (visible in logs); the streaming test passes with no network.

### M8 · Redis: tier rate limits and the cost cache (\~1 week)

**Goal:** Free users get 5 messages a minute, Pro users 50, and a repeated question costs zero tokens.

**Topics:** rate limiting, caching, Redis data structures, atomic Lua scripts

**Build**

- A rate-limit dependency on the chat route: a sliding window on a Redis sorted set, checked and incremented in one Lua script so it is atomic. The limit comes from the user's tier.
- Over the limit: `429` with `Retry-After` and `RateLimit-*` headers; the Next.js app shows a countdown.
- Cache key: `sha256(normalised question + document_id + document content hash + prompt version + model + top_k)`. The content hash means a re-uploaded document never serves a stale answer.
- Check access first, then the cache. A hit replays the stored answer through the same SSE events with `cached: true`, so the client has one code path.
- Single-flight with `SET lock:{key} NX PX 30000`, so two identical questions arriving together make one LLM call.
- An ADR deciding whether cache hits count against the rate limit.
- Tests against a Redis testcontainer.

**Try on purpose:** send 10 requests in one second as a Free user; exactly 5 succeed. Ask the same question twice; the second logs 0 tokens.

**Done when:** both tier limits are tested; a cache hit returns in under 50 ms.

**Gate 2:** upload → ingest → ask → streamed, cited answer works end to end on your laptop, and a repeated question costs nothing.

## Phase 3 — Production on AWS (weeks 13–18)

Phase 3 ends with Folio live on your own domain, built by `terraform apply`, deployed on every merge, and observable down to the token.

### M9 · Production containers and process model (\~1 week)

**Goal:** images you would ship: small, non-root, quick to build, and well-behaved when they start and stop.

**Topics:** multi-stage Dockerfiles, docker-compose, process management, health checks, graceful shutdown

**Build**

- A multi-stage API Dockerfile: a builder stage running `uv sync --frozen --no-dev`, then a slim runtime stage holding only `.venv` and the app, as a non-root user. Use CPU-only torch wheels (or fastembed) to keep it small.
- One image, three commands: API (`fastapi run`), worker (`celery -A app.worker worker`), migrations (`alembic upgrade head`).
- A Next.js image built with `output: "standalone"`.
- The full `docker-compose.yml`: web, api, worker, postgres, redis, plus a one-shot `migrate` service the API waits on (`condition: service_completed_successfully`). This is the brief's compose file.
- Process model: one Uvicorn process per container, scaled by adding containers. The FastAPI docs recommend this on container platforms, and Uvicorn's `--workers` now restarts dead workers itself, so Gunicorn is optional. Learn the Gunicorn setup anyway for plain VMs.
- `/readyz` checks Postgres (`SELECT 1`) and Redis (`PING`) with short timeouts. `/healthz` checks nothing external, so a database blip doesn't restart every API container.
- Graceful shutdown: on SIGTERM, finish in-flight requests and close pools in the lifespan; Celery's warm shutdown finishes the current task.

**Try on purpose:** stop the API container during a streaming answer and see what the browser gets. Tune timeouts until it ends cleanly.

**Done when:** `docker compose up` on a fresh clone runs everything; containers run as non-root; you recorded image sizes and cut the API image well below your first naive build.

### M10 · AWS platform with Terraform (\~2 weeks)

**Goal:** the whole stack on AWS from `terraform apply`, served over HTTPS on your own domain.

**Topics:** module composition, VPC networking, IAM least privilege, managed data services, secrets

**Build these modules, in order**

1. `network`: VPC across 2 AZs, public and private subnets, security groups (load balancer → api and web; api and worker → database and Redis only).
2. `database`: RDS PostgreSQL 17 on a small Graviton instance in private subnets, with `manage_master_user_password = true` so the password lives in Secrets Manager, not in Terraform state. Your Alembic migration enables pgvector.
3. `cache`: a single small ElastiCache node (Valkey or Redis OSS).
4. `registry`: ECR repositories with a lifecycle policy keeping the last 10 images.
5. `ecs-service`, written once and used three times: task definition, service, log group and task role. `api` and `web` sit behind the load balancer; `worker` has none.
6. `edge`: an Application Load Balancer with an HTTPS listener, an ACM certificate, and Route 53 records for `app.<domain>` and `api.<domain>`. Health checks hit `/healthz`; raise the idle timeout for long SSE answers.
7. Secrets: the LLM API key in Secrets Manager, injected through the task definition's `secrets`, never in tfvars or outputs.
8. IAM: the API's task role may put objects only under the upload prefix (needed to sign URLs); the worker's role may only read them. Nothing gets `*`.

**Also build**

- Migrations on AWS: run the API image as a one-off ECS task with `alembic upgrade head` before rolling the services.
- A cost ADR: dev runs without a NAT gateway (tasks in public subnets with public IPs and tight security groups, or VPC endpoints).
- You need one domain in Route 53, or a subdomain of one you own delegated to it, for certificates and `Secure` cookies.

**Try on purpose:** `terraform destroy` everything, then `apply` from zero and time it. Any step that needed the console is a bug in your code.

**Done when:** `https://app.<domain>` works end to end; the database and Redis are unreachable from the internet; a fresh apply needs no manual steps.

### M11 · CI/CD with GitHub Actions (\~1 week)

**Goal:** merge to main and it is tested, built, migrated and deployed, with no AWS keys stored in GitHub.

**Topics:** OIDC federation, Terraform in CI, deploy ordering, safe migrations

**Build**

- A `ci-oidc` Terraform module: GitHub's OIDC provider plus a deploy role trusted only for your repo's `main` branch, and a read-only plan role for pull requests.
- Pull-request workflow: ruff, mypy, pytest (with service containers), `next build`, `terraform fmt -check`, `validate`, and the `plan` posted as a PR comment.
- Main workflow: build and push images tagged with the git SHA → run the migration task → update the ECS services → wait for steady state → smoke-test `/readyz`.
- ECS deployment circuit breaker with automatic rollback.
- Write down the migration rule: every migration must work with the version already running (expand, migrate, then contract in a later release).

**Done when:** a merged PR is live in under 15 minutes with no manual steps; a deliberately failing health check rolls back by itself.

### M12 · Observability and AI cost tracking (\~1 week)

**Goal:** for any chat request, you can see where the time and the money went.

**Topics:** AI observability, OpenTelemetry, structured logging, alarms in Terraform

**Build**

- structlog JSON logs carrying `request_id`, `user_id` and `tenant_id`, bound per request through contextvars.
- OpenTelemetry instrumentation for FastAPI, SQLAlchemy, Redis, Celery and httpx, with trace context carried from the API into Celery tasks. Export to Jaeger in compose locally, and to X-Ray through an ADOT collector sidecar (or a hosted backend) on AWS.
- LLM tracing with Langfuse (self-hosted in compose, or its cloud): prompt version, model, input and output tokens, latency, cache hit or miss.
- A `usage_events` table written on every LLM call, `GET /usage` aggregating by day, and a usage page per workspace in Next.js.
- CloudWatch alarms in Terraform: 5xx rate, p95 latency, RDS CPU, and a custom metric for Celery queue length.

**Done when:** one chat request shows a single trace spanning API → retrieval SQL → LLM call; the usage page agrees with Langfuse's token totals.

### M13 · Hardening and ship (\~1 week)

**Goal:** prove it holds up under load and failure, then write it up.

**Build**

- Load test with k6 or Locust: 50 virtual users mixing uploads, searches and chats against the AWS dev stack, with `LLM_PROVIDER=fake` so it costs nothing. Find the first bottleneck and fix it.
- Game day: kill a worker task mid-ingest, reboot RDS, flush Redis. Record what a user saw each time.
- Security pass: `pip-audit` and `pnpm audit`, the OWASP API Security Top 10 as a checklist, secret rotation.
- README with the architecture diagram, an ADR index, monthly cost, and a three-minute demo video. Then `terraform destroy`.

**Done when:** you can explain every box in the architecture diagram, and one failure you caused and fixed.

**Gate 3:** `terraform apply` from an empty account plus one merge gives a live HTTPS URL, and `terraform destroy` leaves nothing behind.

## Coverage matrix

Every topic and requirement in the brief has a milestone that teaches it, plus Terraform on AWS in four of them.

| Topic from the brief | First learned | Deepened in |
| --- | --- | --- |
| Domain-driven project structure | M0 | M1 |
| Dependency injection (`Depends`, `yield` sessions, current user, settings) | M1, M2 | M3, M7 |
| Pydantic v2 DTOs and pydantic-settings | M0, M1 | M2 |
| Async/await physics | M1 (lab) | M6 |
| Lifespan events | M0 | M1 (pools), M6 (model warm-up), M9 (shutdown) |
| JWT access and refresh tokens | M2 | — |
| OAuth2 password bearer | M2 | — |
| Role-based access control | M3 | M8 (tiers) |
| CORS, Trusted Host, rate limiting | M0, M3 | M8 |
| Streaming over SSE; WebSockets | M7 | M7 stretch |
| Offloading CPU-bound inference | M6 | M5 (worker) |
| Vector database (pgvector) | M6 | M1 (extension), M5 |
| AI observability | M12 | — |
| Large files through presigned URLs | M5 | M4 (bucket and CORS) |
| Async ORM | M1 | — |
| Alembic migrations | M1 | M11 (in CI) |
| Task queues (Celery + Redis) | M5 | M9 |
| Caching | M8 | — |
| Dockerization | M1 (compose) | M9 |
| Process management | M9 | — |
| Testing async systems, mocking LLMs | M2 | M7 |
| Health checks | M0 | M9, M10 |
| Terraform with AWS (your addition) | M4 | M10, M11, M12 |

| Project requirement from the brief | Milestone |
| --- | --- |
| Register, log in with JWT, Free or Pro tier | M2, M3 |
| Free 5 messages a minute, Pro 50 | M8 |
| Upload returns 202 with `job_id`; Celery chunks, embeds, stores in pgvector | M5 |
| Query embedded, cosine search, top 3 chunks | M6 |
| Answer streamed with `StreamingResponse` (SSE) | M7 |
| Same question, same document served from Redis | M8 |
| Layered folder structure | M0 |
| `docker-compose.yml` with FastAPI, Postgres, Redis, Celery | M1, completed in M9 |
| Alembic migration creating users and enabling pgvector | M1 |
| Pytest suite for auth and a mocked LLM stream | M2, M7 |

## AWS cost guardrails and updates to the brief

Only Phase 3 costs real money, and it stays cheap if the stack is destroyed whenever you stop working.

**Cost guardrails**

- The budget alarm (M4) comes before any other resource.
- The load balancer, a NAT gateway, RDS and ElastiCache bill by the hour even when idle. Run `terraform destroy` at the end of a session, or scale ECS services to 0 and stop RDS (AWS restarts a stopped RDS instance after 7 days).
- Use `FakeLLM` for load tests, and set a spending cap with your LLM provider.
- Prefer Graviton (`t4g`) instance classes and single-AZ RDS for dev.
- `default_tags` on every resource, so Cost Explorer can split spend by project.

**Where the brief, or older tutorials, are out of date**

| Common advice | Do this instead | Milestone |
| --- | --- | --- |
| Run Uvicorn under Gunicorn in production | On ECS or Kubernetes, run one Uvicorn process per container; Uvicorn's own `--workers` now restarts dead workers, so Gunicorn is optional ([FastAPI docs](https://fastapi.tiangolo.com/deployment/server-workers/)) | M9 |
| `asyncio.to_thread` for CPU-heavy inference | Works when the library releases the GIL (torch, NumPy, ONNX Runtime); pure-Python CPU work needs a process pool or the Celery worker | M6 |
| A DynamoDB table for Terraform state locks | `use_lockfile = true` on the S3 backend; DynamoDB locking is deprecated ([Terraform S3 backend](https://developer.hashicorp.com/terraform/docs/backends/types/s3)) | M4 |
| python-jose and passlib for auth | PyJWT and `pwdlib[argon2]`, as the [FastAPI security tutorial](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/) now uses | M2 |
| A `yield` DB session used freely inside a stream | Since FastAPI 0.118 that session stays open until the stream ends; use `scope="function"` and a short session for the final write ([FastAPI advanced dependencies](https://fastapi.tiangolo.com/advanced/advanced-dependencies/)) | M7 |

## Reference docs

Keep these open while you build; the first five back the version-specific advice above.

- [FastAPI: Server Workers](https://fastapi.tiangolo.com/deployment/server-workers/)
- [FastAPI: OAuth2 with Password and Bearer JWT](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/)
- [FastAPI: Advanced Dependencies (yield, scope and streaming)](https://fastapi.tiangolo.com/advanced/advanced-dependencies/)
- [Terraform: S3 backend](https://developer.hashicorp.com/terraform/docs/backends/types/s3) and [upgrading to v1.11 (S3 locking GA)](https://developer.hashicorp.com/terraform/language/v1.11.x/upgrade-guides)
- [Next.js blog (16.x releases and security patches)](https://nextjs.org/blog)
- [FastAPI: Dependencies with yield](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/)
- [SQLAlchemy 2.0: asyncio extension](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html)
- [Alembic tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html)
- [pgvector README](https://github.com/pgvector/pgvector)
- [Celery: First steps](https://docs.celeryq.dev/en/stable/getting-started/first-steps-with-celery.html)
- [Terraform AWS provider](https://registry.terraform.io/providers/hashicorp/aws/latest/docs)
- [Amazon ECS developer guide](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/Welcome.html)
