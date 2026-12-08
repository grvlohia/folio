import { ApiStatus } from '@/components/api-status'

export default function Home() {
  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col justify-center gap-6 p-8">
      <h1 className="text-3xl font-semibold tracking-tight">Folio</h1>
      <p className="text-zinc-600">Chat with your documents.</p>
      <section className="rounded-lg border border-zinc-200 p-4">
        <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-zinc-500">
          Backend status
        </h2>
        <ApiStatus />
      </section>
    </main>
  )
}
