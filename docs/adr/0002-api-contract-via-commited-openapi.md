# NNNN. Title in the imperative ("Use X for Y")

- **Date:** YYYY-MM-DD · **Status:** Proposed | Accepted | Superseded by NNNN
- **Context:** the frontend needs types for the API. The options were: hand-written types; generating from the live /openapi.json URL; generating from a committed openapi.json file; and @hey-api/openapi-ts (template) vs openapi-typescript + openapi-fetch (plan).
- **Decision:** the backend exports openapi.json into nextjs-frontend/ with make openapi; openapi-typescript generates types-only schema.d.ts; openapi-fetch provides the typed runtime client. Both generated files are committed, and CI fails if they are stale.
- **Consequences:** the frontend builds without a running API, API changes are visible in PR diffs, and renaming a field breaks tsc. You must remember make openapi (mitigated by the pre-commit hook and CI).
- **Revisit when:** the frontend needs generated React Query hooks or Zod validators (consider openapi-react-query or hey-api plugins).
