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

# ---------- migrations ----------
.PHONY: migrate migration downgrade
migrate: ## Apply all migrations (alembic upgrade head)
	cd $(BACKEND_DIR) && uv run alembic upgrade head

migration: ## Autogenerate a migration: make migration m="add documents"
	@test -n "$(m)" || (echo 'usage: make migration m="what changed"' && exit 1)
	cd $(BACKEND_DIR) && uv run alembic revision --autogenerate -m "$(m)"

downgrade: ## Undo the most recent migration
	cd $(BACKEND_DIR) && uv run alembic downgrade -1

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

check: lint format typecheck test ## Everything CI runs, locally
