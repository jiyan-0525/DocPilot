import { useState, type FormEvent } from 'react'
import { ask, type AskResponse, type RetrievalMode } from '../api'

interface AskPanelProps {
  documentId: string | null
  filename: string | null
}

export function AskPanel({ documentId, filename }: AskPanelProps) {
  const [question, setQuestion] = useState('')
  const [mode, setMode] = useState<RetrievalMode>('vector')
  const [scopeToDocument, setScopeToDocument] = useState(true)
  const [asking, setAsking] = useState(false)
  const [response, setResponse] = useState<AskResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function handleAsk(e: FormEvent) {
    e.preventDefault()
    const trimmed = question.trim()
    if (!trimmed) return

    setAsking(true)
    setError(null)
    try {
      const result = await ask({
        question: trimmed,
        mode,
        document_id: scopeToDocument ? documentId : null,
      })
      setResponse(result)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Question answering failed')
    } finally {
      setAsking(false)
    }
  }

  return (
    <section className="space-y-4 rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <div className="space-y-1">
        <h2 className="text-lg font-semibold">Ask DocPilot</h2>
        <p className="text-sm text-slate-600">
          Ask a question in natural language and get a cited answer grounded in your PDFs.
        </p>
      </div>

      <form onSubmit={handleAsk} className="space-y-3">
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="e.g. What are the mandatory features?"
            className="flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
          <select
            aria-label="Ask retrieval mode"
            value={mode}
            onChange={(e) => setMode(e.target.value as RetrievalMode)}
            className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          >
            <option value="vector">Vector (semantic)</option>
            <option value="keyword">Keyword</option>
          </select>
          <button
            type="submit"
            disabled={!question.trim() || asking}
            className="rounded-md bg-emerald-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {asking ? 'Thinking...' : 'Ask'}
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
            Only ask about <span className="font-medium text-slate-800">{filename}</span>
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

      {response && (
        <div className="space-y-4">
          <div
            className={`space-y-3 rounded-lg border p-4 ${
              response.grounded
                ? 'border-emerald-200 bg-emerald-50/50'
                : 'border-amber-200 bg-amber-50'
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <span
                className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                  response.grounded
                    ? 'bg-emerald-100 text-emerald-800'
                    : 'bg-amber-100 text-amber-800'
                }`}
              >
                {response.grounded ? 'Grounded answer' : 'No supporting evidence'}
              </span>
              <span className="text-xs text-slate-500">{response.mode} mode</span>
            </div>

            <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-900">
              {response.answer}
            </p>

            {response.citations.length > 0 && (
              <div className="flex flex-wrap gap-2 pt-1">
                {response.citations.map((c) => (
                  <span
                    key={`${c.document_id}-${c.page_number}-${c.section}`}
                    className="rounded-full bg-blue-100 px-2.5 py-0.5 text-xs font-medium text-blue-800"
                    title={c.filename}
                  >
                    {c.label} · {c.filename}
                  </span>
                ))}
              </div>
            )}
          </div>

          {response.sources.length > 0 && (
            <details className="rounded-md border border-slate-200 bg-slate-50 p-3">
              <summary className="cursor-pointer text-xs font-medium text-slate-700">
                View {response.sources.length} retrieved source
                {response.sources.length === 1 ? '' : 's'}
              </summary>
              <ul className="mt-3 space-y-2">
                {response.sources.map((hit) => (
                  <li
                    key={hit.chunk_id}
                    className="space-y-1 rounded border border-slate-200 bg-white p-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between text-slate-500">
                      <span className="font-medium text-slate-700">
                        {hit.filename} · p. {hit.page_number}
                        {hit.section ? ` · ${hit.section}` : ''}
                      </span>
                      <span className="font-mono">score: {hit.score.toFixed(3)}</span>
                    </div>
                    <p className="whitespace-pre-wrap text-slate-700">{hit.content}</p>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </section>
  )
}
