export type RetrievalMode = 'vector' | 'keyword'

export interface HealthResponse {
  status: string
}

export interface UploadResponse {
  filename: string
  saved_to: string
  pages: number
  chunks: number
  preview: string
  document_id: string | null
  embedded: boolean
}

export interface DocumentInfo {
  id: string
  filename: string
  status: string
  chunk_count: number
  created_at: string
}

export interface SearchRequest {
  query: string
  top_k?: number
  document_id?: string | null
  mode?: RetrievalMode
}

export interface SearchHit {
  chunk_id: number
  document_id: string
  filename: string
  chunk_index: number
  page_number: number
  section: string
  content: string
  score: number
}

export interface SearchResponse {
  query: string
  mode: RetrievalMode
  results: SearchHit[]
}

export interface AskRequest {
  question: string
  top_k?: number
  document_id?: string | null
  mode?: RetrievalMode
}

export interface Citation {
  document_id: string
  filename: string
  page_number: number
  section: string
  label: string
}

export interface AskResponse {
  question: string
  answer: string
  citations: Citation[]
  sources: SearchHit[]
  grounded: boolean
  mode: RetrievalMode
}

async function parseResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let message = `Request failed (${res.status} ${res.statusText})`
    try {
      const body = (await res.json()) as { detail?: string }
      if (body.detail) {
        message = body.detail
      }
    } catch {
      // Ignore JSON parse errors
    }
    throw new Error(message)
  }

  return res.json() as Promise<T>
}

export async function health(): Promise<HealthResponse> {
  const res = await fetch('/api/healthz')
  return parseResponse<HealthResponse>(res)
}

export async function upload(file: File): Promise<UploadResponse> {
  const formData = new FormData()
  formData.append('file', file)

  const res = await fetch('/api/upload', {
    method: 'POST',
    body: formData,
  })
  return parseResponse<UploadResponse>(res)
}

export async function listDocuments(): Promise<DocumentInfo[]> {
  const res = await fetch('/api/documents')
  return parseResponse<DocumentInfo[]>(res)
}

export async function deleteDocument(id: string): Promise<void> {
  const res = await fetch(`/api/documents/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  })
  if (!res.ok) {
    let message = `Request failed (${res.status} ${res.statusText})`
    try {
      const body = (await res.json()) as { detail?: string }
      if (body.detail) {
        message = body.detail
      }
    } catch {
      // Ignore JSON parse errors
    }
    throw new Error(message)
  }
}

export async function search(req: SearchRequest): Promise<SearchResponse> {
  const res = await fetch('/api/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  return parseResponse<SearchResponse>(res)
}

export async function ask(req: AskRequest): Promise<AskResponse> {
  const res = await fetch('/api/ask', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  return parseResponse<AskResponse>(res)
}
