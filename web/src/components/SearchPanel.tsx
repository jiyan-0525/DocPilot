import { useState, type FormEvent } from 'react'
import {
  search,
  type RetrievalMode,
  type SearchResponse,
} from '../api'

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
    <section className="space-y-4 rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <div className="space-y-1">
        <h2 className="text-lg font-semibold">Search Documents</h2>
        <p className="text-sm text-slate-600">
          Retrieve relevant passages with page-numbered citations.
        </p>
      </div>

      <form onSubmit={handleSearch} className="space-y-3">
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask or search for something in your PDFs..."
            className="flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
          <select
            aria-label="Retrieval mode"
            value={mode}
            onChange={(e) => setMode(e.target.value as RetrievalMode)}
            className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          >
            <option value="vector">Vector (semantic)</option>
            <option value="keyword">Keyword</option>
          </select>
          <button
            type="submit"
            disabled={!query.trim() || searching}
            className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {searching ? 'Searching...' : 'Search'}
          </button>
        </div>

        {documentId && (
          <label className="flex items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={scopeToDocument}
              onChange={(e) => setScopeToDocument(e.target.checked)}
              className="rounded border-slate-300"
            />
            Only search in <span className="font-medium text-slate-800">{filename}</span>
          </label>
        )}
      </form>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
        >
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-3">
          <p className="text-xs text-slate-500">
            {result.results.length} result{result.results.length === 1 ? '' : 's'} ({result.mode}{' '}
            mode)
          </p>

          {result.results.length === 0 ? (
            <p className="rounded-md bg-slate-50 p-4 text-sm text-slate-600">
              No matching chunks found.
            </p>
          ) : (
            <ul className="space-y-3">
              {result.results.map((hit) => (
                <li
                  key={hit.chunk_id}
                  className="space-y-2 rounded-md border border-slate-200 bg-slate-50 p-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded-full bg-blue-100 px-2.5 py-0.5 text-xs font-medium text-blue-800">
                        p. {hit.page_number}
                        {hit.section ? ` · ${hit.section}` : ''}
                      </span>
                      <span className="text-xs font-medium text-slate-700">
                        {hit.filename}
                      </span>
                    </div>
                    <span className="font-mono text-xs text-slate-500">
                      score: {hit.score.toFixed(3)}
                    </span>
                  </div>
                  <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-800">
                    {hit.content}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  )
}
