import { useState, type FormEvent } from 'react'
import { search, type RetrievalMode, type SearchResponse } from '../api'

interface SearchPanelProps {
  documentId: string | null
  filename: string | null
}

export function SearchPanel({ documentId, filename }: SearchPanelProps) {
  const [query, setQuery] = useState('')
  const [mode, setMode] = useState<RetrievalMode>('vector')
  const [scopeToDocument, setScopeToDocument] = useState(true)
  const [searching, setSearching] = useState(false)
  const [result, setResult] = useState<SearchResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function handleSearch(e: FormEvent) {
    e.preventDefault()
    const trimmed = query.trim()
    if (!trimmed) return

    setSearching(true)
    setError(null)
    try {
      const response = await search({
        query: trimmed,
        mode,
        document_id: scopeToDocument ? documentId : null,
      })
      setResult(response)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Search failed')
    } finally {
      setSearching(false)
    }
  }

  return (
    <section className="min-h-[540px] space-y-5 rounded-2xl border border-white/10 bg-slate-900/70 p-5 shadow-xl backdrop-blur-md">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-3.5">
        <div>
          <h2 className="text-sm font-semibold text-white">Vector &amp; Keyword Search</h2>
          <p className="text-xs text-slate-400">
            Inspect raw ranked chunks directly from PostgreSQL + pgvector.
          </p>
        </div>

        <div className="inline-flex rounded-lg border border-white/10 bg-black/30 p-0.5 text-xs">
          <button
            type="button"
            onClick={() => setMode('vector')}
            className={`rounded-md px-2.5 py-1 font-medium transition ${
              mode === 'vector'
                ? 'bg-indigo-500/25 text-indigo-200 ring-1 ring-indigo-400/40'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            Semantic
          </button>
          <button
            type="button"
            onClick={() => setMode('keyword')}
            className={`rounded-md px-2.5 py-1 font-medium transition ${
              mode === 'keyword'
                ? 'bg-indigo-500/25 text-indigo-200 ring-1 ring-indigo-400/40'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            Keyword
          </button>
        </div>
      </div>

      <form onSubmit={handleSearch} className="space-y-3">
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search passages across your indexed PDFs..."
            className="flex-1 rounded-xl border border-white/15 bg-black/35 px-4 py-2.5 text-sm text-white placeholder:text-slate-500 focus:border-cyan-400/70 focus:outline-none focus:ring-2 focus:ring-cyan-400/20"
          />
          <button
            type="submit"
            disabled={!query.trim() || searching}
            className="rounded-xl bg-gradient-to-r from-indigo-500 to-cyan-500 px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-500/25 transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {searching ? 'Searching...' : 'Search'}
          </button>
        </div>

        {documentId && (
          <label className="flex items-center gap-2 text-xs text-slate-400">
            <input
              type="checkbox"
              checked={scopeToDocument}
              onChange={(e) => setScopeToDocument(e.target.checked)}
              className="rounded border-white/20 bg-black/40 text-indigo-500 focus:ring-indigo-500"
            />
            Only search in <span className="font-medium text-slate-200">{filename}</span>
          </label>
        )}
      </form>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3.5 text-xs text-rose-200"
        >
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-3">
          <p className="text-xs text-slate-400">
            {result.results.length} matching chunk{result.results.length === 1 ? '' : 's'} (
            {result.mode} mode)
          </p>

          {result.results.length === 0 ? (
            <p className="rounded-xl border border-white/10 bg-black/20 p-4 text-sm text-slate-400">
              No matching chunks found.
            </p>
          ) : (
            <ul className="space-y-3">
              {result.results.map((hit) => {
                const pct = Math.max(4, Math.min(100, Math.round(hit.score * 100)))
                return (
                  <li
                    key={hit.chunk_id}
                    className="space-y-2.5 rounded-xl border border-white/10 bg-white/[0.03] p-4 transition hover:border-indigo-400/40 hover:bg-white/[0.05]"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded-full bg-indigo-500/15 px-2.5 py-0.5 text-xs font-medium text-indigo-200 ring-1 ring-indigo-400/30">
                          p. {hit.page_number}
                          {hit.section ? ` · ${hit.section}` : ''}
                        </span>
                        <span className="text-xs font-medium text-slate-200">
                          {hit.filename}
                        </span>
                      </div>
                      <div className="flex items-center gap-2">
                        <div className="h-1.5 w-16 overflow-hidden rounded-full bg-white/10">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-indigo-400 to-cyan-400"
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                        <span className="font-mono text-[11px] text-cyan-300">
                          {hit.score.toFixed(3)}
                        </span>
                      </div>
                    </div>
                    <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-300">
                      {hit.content}
                    </p>
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      )}
    </section>
  )
}
