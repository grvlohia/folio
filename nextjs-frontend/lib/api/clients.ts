import createClient from 'openapi-fetch'

import type { paths } from './schema'

/**
 * Typed client for the Folio API.
 *
 * `paths` is generated from FastAPI's OpenAPI schema (`pnpm generate:api`),
 * so every URL, parameter and response body here is checked by TypeScript.
 */
export const api = createClient<paths>({
  baseUrl: process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000'
})
