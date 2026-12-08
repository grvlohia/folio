import type { components } from './schema'

/** Shorthand for a schema (Pydantic model) defined by the API. */
export type Schema<Name extends keyof components['schemas']> =
  components['schemas'][Name]
