import { useState, type FormEvent } from 'react'
import { ask, type AskResponse, type RetrievalMode } from '../api'

interface AskPanelProps {
  documentId: string | null
  filename: string | null
}

interface Turn {
  id: number
  question: string
  response: AskResponse
}

const STARTER_PROMPTS = [
  {
    title: 'Summarize Document',
    query: 'What is this document about?',
    hint: 'High-level overview with page citations',
  },
  {
    title: 'Mandatory Features',
    query: 'What are the mandatory features?',
    hint: 'Extract core requirements',
  },
  {
    title: 'Evaluation Criteria',
    query: 'What are the evaluation criteria?',
    hint: 'Find grading & testing rules',
  },
]

export function AskPanel({ documentId, filename }: AskPanelProps) {
  const [question, setQuestion] = useState('')
  const [mode, setMode] = useState<RetrievalMode>('vector')
  const [scopeToDocument, setScopeToDocument] = useState(true)
  const [asking, setAsking] = useState(false)
  const [turns, setTurns] = useState<Turn[]>([])
  const [highlightedSourceKey, setHighlightedSourceKey] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function submitQuestion(text: string) {
    const trimmed = text.trim()
    if (!trimmed) return

    setAsking(true)
    setError(null)
    try {
      const result = await ask({
        question: trimmed,
        mode,
        document_id: scopeToDocument ? documentId : null,
      })
      setTurns((prev) => [...prev, { id: Date.now(), question: trimmed, response: result }])
      setQuestion('')
      setHighlightedSourceKey(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Question answering failed')
    } finally {
      setAsking(false)
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    await submitQuestion(question)
  }

  return (
    <section className="flex min-h-[540px] flex-col justify-between rounded-2xl border border-white/10 bg-slate-900/70 p-5 shadow-xl backdrop-blur-md">
      {/* Header */}
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-3.5">
        <div>
          <h2 className="text-sm font-semibold text-white">Ask DocPilot</h2>
          <p className="text-xs text-slate-400">
            Grounded answers strictly from your PDFs — refuses when evidence is missing.
          </p>
        </div>

        <div className="flex items-center gap-2">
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

          {turns.length > 0 && (
            <button
              type="button"
              onClick={() => setTurns([])}
              className="rounded-lg border border-white/10 px-2.5 py-1 text-xs text-slate-400 transition hover:border-white/20 hover:text-white"
            >
              Clear
            </button>
          )}
        </div>
      </div>

      {/* Conversation Area */}
      <div className="flex-1 space-y-5 overflow-y-auto py-2">
        {turns.length === 0 && !asking && (
          <div className="flex flex-col items-center justify-center py-8 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-500/20 to-cyan-500/20 text-cyan-300 ring-1 ring-cyan-400/30">
              <svg
                className="h-6 w-6"
                fill="none"
                viewBox="0 0 24 24"
                strokeWidth={1.6}
                stroke="currentColor"
                aria-hidden="true"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M9.813 15.904 9 18.75l-.813-2.846a4.5 4.5 0 0 0-3.09-3.09L2.25 12l2.846-.813a4.5 4.5 0 0 0 3.09-3.09L9 5.25l.813 2.846a4.5 4.5 0 0 0 3.09 3.09L15.75 12l-2.846.813a4.5 4.5 0 0 0-3.09 3.09ZM18.259 8.715 18 9.75l-.259-1.035a3.375 3.375 0 0 0-2.455-2.456L14.25 6l1.036-.259a3.375 3.375 0 0 0 2.455-2.456L18 2.25l.259 1.035a3.375 3.375 0 0 0 2.456 2.456L21.75 6l-1.035.259a3.375 3.375 0 0 0-2.456 2.456Z"
                />
              </svg>
            </div>
            <h3 className="text-base font-semibold text-white">
              Ask anything about your documents
            </h3>
            <p className="mt-1 max-w-md text-xs text-slate-400">
              Every answer cites exact page numbers so you can verify claims directly against the
              original PDF passages.
            </p>

            <div className="mt-6 grid w-full gap-2.5 sm:grid-cols-3">
              {STARTER_PROMPTS.map((item) => (
                <button
                  key={item.title}
                  type="button"
                  disabled={asking}
                  onClick={() => void submitQuestion(item.query)}
                  className="group rounded-xl border border-white/10 bg-white/[0.03] p-3.5 text-left transition hover:border-indigo-400/40 hover:bg-indigo-500/10"
                >
                  <p className="text-xs font-semibold text-indigo-200 group-hover:text-cyan-200">
                    {item.title}
                  </p>
                  <p className="mt-1 text-[11px] text-slate-400">{item.hint}</p>
                </button>
              ))}
            </div>
          </div>
        )}

        {turns.map((turn) => {
          const { response } = turn
          const hasHighlightInTurn = response.sources.some(
            (s) =>
              `${turn.id}-${s.document_id}-${s.page_number}` === highlightedSourceKey,
          )

          return (
            <div key={turn.id} className="space-y-3">
              {/* User Question Bubble */}
              <div className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-tr-sm bg-gradient-to-r from-indigo-600 to-blue-600 px-4 py-2.5 text-sm text-white shadow-md shadow-indigo-500/20">
                  {turn.question}
                </div>
              </div>

              {/* AI Answer Card */}
              <div
                className={`space-y-3.5 rounded-2xl border p-5 ${
                  response.grounded
                    ? 'border-emerald-400/25 bg-gradient-to-br from-emerald-500/[0.08] via-slate-900/80 to-indigo-500/[0.06]'
                    : 'border-amber-400/30 bg-amber-500/10'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                      response.grounded
                        ? 'bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-400/30'
                        : 'bg-amber-500/15 text-amber-300 ring-1 ring-amber-400/30'
                    }`}
                  >
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${
                        response.grounded ? 'bg-emerald-400' : 'bg-amber-400'
                      }`}
                    />
                    {response.grounded ? 'Grounded Answer' : 'No Supporting Evidence'}
                  </span>
                  <span className="text-[11px] text-slate-400">
                    {response.sources.length} source{response.sources.length === 1 ? '' : 's'} ·{' '}
                    {response.mode}
                  </span>
                </div>

                <p className="whitespace-pre-wrap text-sm leading-7 text-slate-100">
                  {response.answer}
                </p>

                {response.citations.length > 0 && (
                  <div className="flex flex-wrap gap-2 border-t border-white/10 pt-3">
                    {response.citations.map((c) => {
                      const key = `${turn.id}-${c.document_id}-${c.page_number}`
                      const isSelected = highlightedSourceKey === key
                      return (
                        <button
                          key={`${c.document_id}-${c.page_number}-${c.section}`}
                          type="button"
                          onClick={() =>
                            setHighlightedSourceKey(isSelected ? null : key)
                          }
                          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium transition ${
                            isSelected
                              ? 'bg-cyan-500/25 text-cyan-200 ring-1 ring-cyan-400'
                              : 'bg-indigo-500/15 text-indigo-200 ring-1 ring-indigo-400/30 hover:bg-indigo-500/25'
                          }`}
                          title="Click to highlight source passage"
                        >
                          <span>{c.label}</span>
                          <span className="text-indigo-400">·</span>
                          <span className="max-w-[140px] truncate opacity-85">
                            {c.filename}
                          </span>
                        </button>
                      )
                    })}
                  </div>
                )}

                {response.sources.length > 0 && (
                  <details
                    open={hasHighlightInTurn}
                    className="rounded-xl border border-white/10 bg-black/25 p-3.5"
                  >
                    <summary className="cursor-pointer text-xs font-medium text-slate-300 hover:text-white">
                      Inspect {response.sources.length} retrieved passage
                      {response.sources.length === 1 ? '' : 's'}
                    </summary>
                    <ul className="mt-3 space-y-2.5">
                      {response.sources.map((hit) => {
                        const key = `${turn.id}-${hit.document_id}-${hit.page_number}`
                        const isHighlighted = highlightedSourceKey === key
                        return (
                          <li
                            key={hit.chunk_id}
                            className={`space-y-1.5 rounded-lg border p-3 text-xs transition ${
                              isHighlighted
                                ? 'border-cyan-400/60 bg-cyan-500/10'
                                : 'border-white/10 bg-white/[0.03]'
                            }`}
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="font-medium text-indigo-200">
                                {hit.filename} · p. {hit.page_number}
                                {hit.section ? ` · ${hit.section}` : ''}
                              </span>
                              <span className="rounded bg-white/10 px-1.5 py-0.5 font-mono text-[11px] text-slate-300">
                                score {hit.score.toFixed(3)}
                              </span>
                            </div>
                            <p className="whitespace-pre-wrap leading-relaxed text-slate-300">
                              {hit.content}
                            </p>
                          </li>
                        )
                      })}
                    </ul>
                  </details>
                )}
              </div>
            </div>
          )
        })}

        {asking && (
          <div className="space-y-3 rounded-2xl border border-indigo-400/20 bg-indigo-500/[0.06] p-5">
            <div className="flex items-center gap-2 text-xs font-medium text-indigo-300">
              <span className="h-2 w-2 animate-ping rounded-full bg-cyan-400" />
              Retrieving passages &amp; generating cited answer...
            </div>
            <div className="space-y-2">
              <div className="h-3 w-full animate-pulse rounded bg-white/10" />
              <div className="h-3 w-5/6 animate-pulse rounded bg-white/10" />
              <div className="h-3 w-2/3 animate-pulse rounded bg-white/10" />
            </div>
          </div>
        )}
      </div>

      {/* Error + Composer */}
      <div className="mt-4 space-y-3 border-t border-white/10 pt-4">
        {error && (
          <div
            role="alert"
            className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200"
          >
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-2.5">
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask a follow-up question about your PDFs..."
              className="flex-1 rounded-xl border border-white/15 bg-black/35 px-4 py-2.5 text-sm text-white placeholder:text-slate-500 focus:border-cyan-400/70 focus:outline-none focus:ring-2 focus:ring-cyan-400/20"
            />
            <button
              type="submit"
              disabled={!question.trim() || asking}
              className="rounded-xl bg-gradient-to-r from-indigo-500 to-cyan-500 px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-500/25 transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {asking ? 'Thinking...' : 'Ask'}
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
      </div>
    </section>
  )
}
