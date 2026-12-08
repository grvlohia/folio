# 0001. Use a shared repo for frontend and backend instead of two separate repos

- **Date:** 2026-12-08 · **Status:** Proposed | Accepted | Superseded by NNNN
- **Context:** the plan suggests apps/api and apps/web; the nextjs-fastapi-template uses fastapi_backend/ and nextjs-frontend/ with a root Makefile. The options were apps/*, a separate repo per app, or the template's layout.
- **Decision:** one repo, two sibling apps named like the template, each with its own package manager (uv and pnpm), glued by a root Makefile, pre-commit and CI. No JS or Python workspace tooling (Turborepo, uv workspaces).
- **Consequences:** one PR can change API and UI together, and the contract check works. Each app's tooling stays standard. Every command needs cd <app>, which the Makefile hides.
- **Revisit when:** a second Python service or a shared TS package appears (uv workspace or pnpm workspace).
