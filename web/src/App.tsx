import { useEffect, useState, type DragEvent, type FormEvent } from 'react'
import {
  UNAUTHORIZED_EVENT,
  clearToken,
  deleteDocument,
  getToken,
  health,
  listDocuments,
  me,
  upload,
  type DocumentInfo,
  type UploadResponse,
  type UserInfo,
} from './api'
import { AskPanel } from './components/AskPanel'
import { AuthPanel } from './components/AuthPanel'
import { SearchPanel } from './components/SearchPanel'

type ActiveTab = 'ask' | 'search'

interface DocumentItem {
  document_id: string | null
  filename: string
  chunks: number
  embedded: boolean
  pages?: number
  preview?: string
}

function fromDocumentInfo(doc: DocumentInfo): DocumentItem {
  return {
    document_id: doc.id,
    filename: doc.filename,
    chunks: doc.chunk_count,
    embedded: doc.status === 'indexed',
  }
}

function fromUploadResponse(doc: UploadResponse): DocumentItem {
  return {
    document_id: doc.document_id,
    filename: doc.filename,
    chunks: doc.chunks,
    embedded: doc.embedded,
    pages: doc.pages,
    preview: doc.preview,
  }
}

export function App() {
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [dragging, setDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [documents, setDocuments] = useState<DocumentItem[]>([])
  const [activeDocIndex, setActiveDocIndex] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [activeTab, setActiveTab] = useState<ActiveTab>('ask')
  const [apiStatus, setApiStatus] = useState<'checking' | 'online' | 'offline'>('checking')
  const [user, setUser] = useState<UserInfo | null>(null)
  const [authChecking, setAuthChecking] = useState(() => Boolean(getToken()))

  const activeDoc =
    activeDocIndex !== null && documents[activeDocIndex] ? documents[activeDocIndex] : null

  useEffect(() => {
    let cancelled = false
    health()
      .then(() => {
        if (!cancelled) setApiStatus('online')
      })
      .catch(() => {
        if (!cancelled) setApiStatus('offline')
      })

    if (getToken()) {
      me()
        .then((currentUser) => {
          if (!cancelled) setUser(currentUser)
        })
        .catch(() => {
          clearToken()
          if (!cancelled) setUser(null)
        })
        .finally(() => {
          if (!cancelled) setAuthChecking(false)
        })
    }

    function handleUnauthorized() {
      setUser(null)
      setDocuments([])
      setActiveDocIndex(null)
    }

    window.addEventListener(UNAUTHORIZED_EVENT, handleUnauthorized)
    return () => {
      cancelled = true
      window.removeEventListener(UNAUTHORIZED_EVENT, handleUnauthorized)
    }
  }, [])

  useEffect(() => {
    if (!user) {
      return
    }
    let cancelled = false
    listDocuments()
      .then((docs) => {
        if (!cancelled) {
          setDocuments(docs.map(fromDocumentInfo))
        }
      })
      .catch(() => {
        // Ignore if database persistence is disabled (503)
      })
    return () => {
      cancelled = true
    }
  }, [user])

  function handleLogout() {
    clearToken()
    setUser(null)
    setDocuments([])
    setActiveDocIndex(null)
    setError(null)
  }

  async function handleUpload(e: FormEvent) {
    e.preventDefault()
    if (!selectedFile) return

    setUploading(true)
    setError(null)
    try {
      const result = await upload(selectedFile)
      setDocuments((prev) => [fromUploadResponse(result), ...prev])
      setActiveDocIndex(0)
      setSelectedFile(null)
      setApiStatus('online')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed')
    } finally {
      setUploading(false)
    }
  }

  async function handleDelete(idx: number) {
    const target = documents[idx]
    if (!target) return

    setError(null)
    if (target.document_id) {
      setDeletingId(target.document_id)
      try {
        await deleteDocument(target.document_id)
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Delete failed')
        setDeletingId(null)
        return
      }
      setDeletingId(null)
    }

    setDocuments((prev) => prev.filter((_, i) => i !== idx))
    setActiveDocIndex((prev) => {
      if (prev === null) return null
      if (prev === idx) return null
      return prev > idx ? prev - 1 : prev
    })
  }

  function handleDrop(e: DragEvent<HTMLLabelElement>) {
    e.preventDefault()
    setDragging(false)
    const file = e.dataTransfer.files?.[0] ?? null
    if (file) {
      setSelectedFile(file)
      setError(null)
    }
  }

  return (
    <div className="relative min-h-screen overflow-x-hidden bg-[#090d16] text-slate-100">
      {/* Ambient gradient glow */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 overflow-hidden"
      >
        <div className="absolute -top-40 left-1/4 h-96 w-96 rounded-full bg-indigo-600/20 blur-[120px]" />
        <div className="absolute top-20 right-1/4 h-80 w-80 rounded-full bg-cyan-500/15 blur-[120px]" />
      </div>

      {/* Top Glass Navbar */}
      <header className="sticky top-0 z-20 border-b border-white/10 bg-[#090d16]/80 backdrop-blur-xl">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 via-blue-500 to-cyan-400 text-sm font-bold text-white shadow-lg shadow-indigo-500/30">
              <svg
                className="h-5 w-5"
                fill="none"
                viewBox="0 0 24 24"
                strokeWidth={2}
                stroke="currentColor"
                aria-hidden="true"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M19.5 14.25v-2.625a3.375 3.375 0 0 0-3.375-3.375h-1.5A1.125 1.125 0 0 1 13.5 7.125v-1.5a3.375 3.375 0 0 0-3.375-3.375H8.25m0 12.75h7.5m-7.5 3H12M10.5 2.25H5.625c-.621 0-1.125.504-1.125 1.125v17.25c0 .621.504 1.125 1.125 1.125h12.75c.621 0 1.125-.504 1.125-1.125V11.25a9 9 0 0 0-9-9Z"
                />
              </svg>
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="bg-gradient-to-r from-white via-indigo-100 to-cyan-200 bg-clip-text text-lg font-bold tracking-tight text-transparent">
                  DocPilot
                </h1>
                <span className="hidden rounded-md border border-indigo-400/30 bg-indigo-500/15 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-indigo-300 sm:inline-block">
                  RAG Studio
                </span>
              </div>
              <p className="text-xs text-slate-400">
                Upload PDFs · Ask in natural language · Verify page citations
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <div className="hidden items-center gap-1.5 rounded-full border border-white/10 bg-white/5 px-3 py-1 text-[11px] text-slate-400 md:flex">
              <span className="text-cyan-300">Go</span>
              <span>·</span>
              <span className="text-indigo-300">FastAPI</span>
              <span>·</span>
              <span className="text-emerald-300">pgvector</span>
            </div>

            <div className="flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-3 py-1 text-xs font-medium text-slate-300">
              <span
                className={`h-2 w-2 rounded-full ${
                  apiStatus === 'online'
                    ? 'bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.8)]'
                    : apiStatus === 'offline'
                      ? 'bg-rose-500 shadow-[0_0_8px_rgba(244,63,94,0.8)]'
                      : 'animate-pulse bg-amber-400'
                }`}
              />
              {apiStatus === 'online'
                ? 'Online'
                : apiStatus === 'offline'
                  ? 'Offline'
                  : 'Checking...'}
            </div>

            {user && (
              <div className="flex items-center gap-2 rounded-full border border-white/10 bg-white/5 pl-3 pr-1.5 py-1 text-xs text-slate-300">
                <span className="hidden max-w-[160px] truncate sm:inline">{user.email}</span>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="rounded-full bg-white/10 px-2.5 py-0.5 text-[11px] font-medium text-slate-200 transition hover:bg-white/20"
                >
                  Sign out
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Main Workspace */}
      {authChecking ? (
        <main className="relative z-10 mx-auto max-w-6xl px-4 py-16 text-center text-sm text-slate-400">
          Checking session...
        </main>
      ) : !user ? (
        <main className="relative z-10 mx-auto max-w-6xl px-4 py-8 sm:px-6">
          <AuthPanel onAuthenticated={setUser} />
        </main>
      ) : (
      <main className="relative z-10 mx-auto grid max-w-6xl gap-6 px-4 py-7 sm:px-6 lg:grid-cols-12">
        {/* Left Sidebar */}
        <aside className="space-y-5 lg:col-span-4">
          {/* Upload Card */}
          <section className="rounded-2xl border border-white/10 bg-slate-900/70 p-5 shadow-xl backdrop-blur-md">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <h2 className="text-sm font-semibold text-white">Document Ingestion</h2>
                <p className="mt-0.5 text-xs text-slate-400">
                  Validated by Go gateway → embedded in pgvector
                </p>
              </div>
            </div>

            <form onSubmit={handleUpload} className="space-y-3.5">
              <label
                onDragOver={(e) => {
                  e.preventDefault()
                  setDragging(true)
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={handleDrop}
                className={`group flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-4 py-7 text-center transition ${
                  dragging
                    ? 'border-cyan-400 bg-cyan-500/10'
                    : 'border-white/15 bg-white/[0.03] hover:border-indigo-400/60 hover:bg-indigo-500/[0.06]'
                }`}
              >
                <div className="mb-2.5 flex h-11 w-11 items-center justify-center rounded-full bg-indigo-500/15 text-indigo-300 ring-1 ring-indigo-400/30 transition group-hover:scale-105 group-hover:text-cyan-300">
                  <svg
                    className="h-5 w-5"
                    fill="none"
                    viewBox="0 0 24 24"
                    strokeWidth={1.8}
                    stroke="currentColor"
                    aria-hidden="true"
                  >
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      d="M12 16.5V9.75m0 0 3 3m-3-3-3 3M6.75 19.5a4.5 4.5 0 0 1-1.41-8.775 5.25 5.25 0 0 1 10.233-2.33 3 3 0 0 1 3.758 3.848A3.752 3.752 0 0 1 18 19.5H6.75Z"
                    />
                  </svg>
                </div>
                <span className="max-w-full truncate text-sm font-medium text-slate-200">
                  {selectedFile ? selectedFile.name : 'Drop your PDF here'}
                </span>
                <span className="mt-1 text-xs text-slate-400">
                  {selectedFile
                    ? `${(selectedFile.size / 1024).toFixed(1)} KB · Ready to index`
                    : 'or click to browse · max 20 MB'}
                </span>
                <input
                  type="file"
                  accept=".pdf,application/pdf"
                  onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                  className="sr-only"
                />
              </label>

              <button
                type="submit"
                disabled={!selectedFile || uploading}
                className="w-full rounded-xl bg-gradient-to-r from-indigo-500 via-blue-500 to-cyan-500 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-500/25 transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40"
              >
                {uploading ? 'Extracting & Embedding...' : 'Upload & Index PDF'}
              </button>
            </form>

            {error && (
              <div
                role="alert"
                className="mt-4 rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200"
              >
                {error}
              </div>
            )}
          </section>

          {/* Session Library */}
          {documents.length > 0 && (
            <section className="space-y-3 rounded-2xl border border-white/10 bg-slate-900/70 p-5 shadow-xl backdrop-blur-md">
              <div className="flex items-center justify-between">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Documents ({documents.length})
                </h2>
                {activeDoc && (
                  <button
                    type="button"
                    onClick={() => setActiveDocIndex(null)}
                    className="text-[11px] text-cyan-400 hover:text-cyan-300"
                  >
                    Search all
                  </button>
                )}
              </div>

              <ul className="space-y-2">
                {documents.map((doc, idx) => {
                  const isActive = idx === activeDocIndex
                  const isDeleting =
                    doc.document_id !== null && deletingId === doc.document_id
                  return (
                    <li
                      key={`${doc.document_id ?? doc.filename}-${idx}`}
                      className={`flex items-stretch gap-1 rounded-xl border transition ${
                        isActive
                          ? 'border-indigo-400/50 bg-indigo-500/15 shadow-sm'
                          : 'border-white/5 bg-white/[0.03] hover:border-white/15 hover:bg-white/[0.06]'
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => setActiveDocIndex(idx)}
                        className="min-w-0 flex-1 p-3 text-left"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-sm font-medium text-white">
                            {doc.filename}
                          </span>
                          <span
                            className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                              doc.embedded
                                ? 'bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-400/30'
                                : 'bg-amber-500/15 text-amber-300 ring-1 ring-amber-400/30'
                            }`}
                          >
                            {doc.embedded ? 'Indexed' : 'Extracted'}
                          </span>
                        </div>
                        <div className="mt-1.5 flex items-center gap-3 text-[11px] text-slate-400">
                          {doc.pages !== undefined && (
                            <>
                              <span>{doc.pages} pages</span>
                              <span>·</span>
                            </>
                          )}
                          <span>{doc.chunks} chunks</span>
                        </div>
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDelete(idx)}
                        disabled={isDeleting}
                        aria-label={`Delete ${doc.filename}`}
                        title={`Delete ${doc.filename}`}
                        className="flex shrink-0 items-center justify-center rounded-r-xl px-2.5 text-slate-400 transition hover:bg-rose-500/15 hover:text-rose-300 disabled:cursor-not-allowed disabled:opacity-40"
                      >
                        <svg
                          className="h-4 w-4"
                          fill="none"
                          viewBox="0 0 24 24"
                          strokeWidth={1.75}
                          stroke="currentColor"
                          aria-hidden="true"
                        >
                          <path
                            strokeLinecap="round"
                            strokeLinejoin="round"
                            d="M14.74 9l-.346 9m-4.788 0L9.26 9m9.968-3.21c.342.052.682.107 1.022.166m-1.022-.165L18.16 19.673a2.25 2.25 0 0 1-2.244 2.077H8.084a2.25 2.25 0 0 1-2.244-2.077L4.772 5.79m14.456 0a48.108 48.108 0 0 0-3.478-.397m-12 .562c.34-.059.68-.114 1.022-.165m0 0a48.11 48.11 0 0 1 3.478-.397m7.5 0v-.916c0-1.18-.91-2.164-2.09-2.201a51.964 51.964 0 0 0-3.32 0c-1.18.037-2.09 1.022-2.09 2.201v.916m7.5 0a48.667 48.667 0 0 0-7.5 0"
                          />
                        </svg>
                      </button>
                    </li>
                  )
                })}
              </ul>

              {activeDoc?.preview && (
                <details className="rounded-xl border border-white/10 bg-black/25 p-3">
                  <summary className="cursor-pointer text-xs font-medium text-slate-300 hover:text-white">
                    Preview extracted text
                  </summary>
                  <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap font-sans text-xs leading-relaxed text-slate-400">
                    {activeDoc.preview}
                  </pre>
                </details>
              )}
            </section>
          )}
        </aside>

        {/* Right Main Workspace */}
        <div className="space-y-4 lg:col-span-8">
          <div className="flex items-center justify-between gap-3">
            <div className="inline-flex rounded-xl border border-white/10 bg-slate-900/80 p-1 backdrop-blur">
              <button
                type="button"
                onClick={() => setActiveTab('ask')}
                className={`rounded-lg px-4 py-1.5 text-sm font-medium transition ${
                  activeTab === 'ask'
                    ? 'bg-gradient-to-r from-indigo-500 to-blue-500 text-white shadow-md shadow-indigo-500/25'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                AI Copilot
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('search')}
                className={`rounded-lg px-4 py-1.5 text-sm font-medium transition ${
                  activeTab === 'search'
                    ? 'bg-gradient-to-r from-indigo-500 to-blue-500 text-white shadow-md shadow-indigo-500/25'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                Vector Search
              </button>
            </div>

            {activeDoc && (
              <div className="hidden items-center gap-1.5 rounded-full border border-indigo-400/25 bg-indigo-500/10 px-3 py-1 text-xs text-indigo-200 sm:flex">
                <span className="h-1.5 w-1.5 rounded-full bg-cyan-400" />
                Scoped to <span className="max-w-[160px] truncate font-semibold">{activeDoc.filename}</span>
              </div>
            )}
          </div>

          {activeTab === 'ask' ? (
            <AskPanel
              documentId={activeDoc?.document_id ?? null}
              filename={activeDoc?.filename ?? null}
            />
          ) : (
            <SearchPanel
              documentId={activeDoc?.document_id ?? null}
              filename={activeDoc?.filename ?? null}
            />
          )}
        </div>
      </main>
      )}
    </div>
  )
}

export default App
