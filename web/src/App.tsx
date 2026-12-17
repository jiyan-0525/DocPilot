import { useState, type FormEvent } from 'react'
import { upload, type UploadResponse } from './api'
import { AskPanel } from './components/AskPanel'
import { SearchPanel } from './components/SearchPanel'

export function App() {
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [uploading, setUploading] = useState(false)
  const [uploaded, setUploaded] = useState<UploadResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function handleUpload(e: FormEvent) {
    e.preventDefault()
    if (!selectedFile) return

    setUploading(true)
    setError(null)
    try {
      const result = await upload(selectedFile)
      setUploaded(result)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed')
    } finally {
      setUploading(false)
    }
  }

  return (
    <main className="mx-auto max-w-3xl space-y-6 p-6 text-slate-900">
      <header className="space-y-1">
        <h1 className="text-3xl font-bold tracking-tight">DocPilot</h1>
        <p className="text-slate-600">
          Upload a PDF and search with page-numbered citations.
        </p>
      </header>

      <form
        onSubmit={handleUpload}
        className="flex flex-col gap-4 rounded-lg border border-slate-200 bg-white p-4 shadow-sm sm:flex-row sm:items-center sm:justify-between"
      >
        <input
          type="file"
          accept=".pdf,application/pdf"
          onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
          className="text-sm text-slate-700 file:mr-4 file:rounded file:border-0 file:bg-slate-100 file:px-3 file:py-2 file:text-sm file:font-medium file:text-slate-700 hover:file:bg-slate-200"
        />
        <button
          type="submit"
          disabled={!selectedFile || uploading}
          className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {uploading ? 'Uploading...' : 'Upload PDF'}
        </button>
      </form>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
        >
          {error}
        </div>
      )}

      {uploaded && (
        <section className="space-y-4 rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold">{uploaded.filename}</h2>
            <span
              className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                uploaded.embedded
                  ? 'bg-emerald-100 text-emerald-800'
                  : 'bg-amber-100 text-amber-800'
              }`}
            >
              {uploaded.embedded ? 'Indexed (pgvector)' : 'Extracted only'}
            </span>
          </div>

          <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
            <div className="rounded bg-slate-50 p-2.5">
              <dt className="text-slate-500">Pages</dt>
              <dd className="font-semibold">{uploaded.pages}</dd>
            </div>
            <div className="rounded bg-slate-50 p-2.5">
              <dt className="text-slate-500">Chunks</dt>
              <dd className="font-semibold">{uploaded.chunks}</dd>
            </div>
            <div className="col-span-2 rounded bg-slate-50 p-2.5 sm:col-span-1">
              <dt className="text-slate-500">Document ID</dt>
              <dd className="truncate font-mono text-xs font-semibold">
                {uploaded.document_id ?? 'Not persisted'}
              </dd>
            </div>
          </dl>

          {uploaded.preview && (
            <div className="space-y-1">
              <h3 className="text-xs font-medium uppercase tracking-wide text-slate-500">
                Preview
              </h3>
              <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded bg-slate-50 p-3 text-xs text-slate-700">
                {uploaded.preview}
              </pre>
            </div>
          )}
        </section>
      )}
      <AskPanel
        documentId={uploaded?.document_id ?? null}
        filename={uploaded?.filename ?? null}
      />

      <SearchPanel
        documentId={uploaded?.document_id ?? null}
        filename={uploaded?.filename ?? null}
      />
    </main>
  )
}

export default App
