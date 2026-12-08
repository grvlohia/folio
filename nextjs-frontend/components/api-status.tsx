'use client'

import { api } from '@/lib/api/clients'
import { Schema } from '@/lib/api/types'
import { useEffect, useState } from 'react'

type Status =
  | { kind: 'loading' }
  | { kind: 'healthy'; health: Schema<'HealthResponse'> }
  | { kind: 'down'; reason: string }

export function ApiStatus() {
  const [status, setStatus] = useState<Status>({ kind: 'loading' })

  useEffect(() => {
    const controller = new AbortController()

    api
      .GET('/healthz', { signal: controller.signal })
      .then(({ data, response }) => {
        if (data?.status === 'ok') {
          setStatus({ kind: 'healthy', health: data })
        } else {
          setStatus({ kind: 'down', reason: `HTTP ${response.status}` })
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        // A CORS rejection lands here as a TypeError ("Failed to fetch"):
        // the browser hides the response from us, so there is no status code.
        const reason = error instanceof Error ? error.message : 'Network error'
        setStatus({ kind: 'down', reason })
      })

    return () => controller.abort()
  }, [])

  if (status.kind === 'loading') {
    return <p className="text-zinc-500">Checking API…</p>
  }

  if (status.kind === 'down') {
    return (
      <p className="font-medium text-red-600" role="alert">
        API unreachable: {status.reason}
      </p>
    )
  }

  const { health } = status
  return (
    <div className="space-y-1">
      <p className="font-medium text-green-600">API healthy</p>
      <p className="text-sm text-zinc-500">
        {health.service} v{health.version} · {health.environment}
      </p>
    </div>
  )
}
