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
make up                                        # Postgres (pgvector) + Redis in Docker
make migrate                                   # alembic upgrade head
make dev
```
