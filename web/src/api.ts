export type RetrievalMode = 'vector' | 'keyword'

export interface HealthResponse {
  status: string
}

export interface UserInfo {
  id: string
  email: string
}

export interface AuthResponse {
  access_token: string
  token_type: string
  user: UserInfo
}

const TOKEN_STORAGE_KEY = 'docpilot_token'
export const UNAUTHORIZED_EVENT = 'docpilot:unauthorized'

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY)
  } catch {
    return null
  }
}

export function setToken(token: string): void {
  try {
    localStorage.setItem(TOKEN_STORAGE_KEY, token)
  } catch {
    // Ignore storage errors
  }
}

export function clearToken(): void {
  try {
    localStorage.removeItem(TOKEN_STORAGE_KEY)
  } catch {
    // Ignore storage errors
  }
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

async function authFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const res = await fetch(input, { ...init, headers })
  if (res.status === 401) {
    clearToken()
    window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
  }
  return res
}

async function parseError(res: Response): Promise<string> {
  let message = `Request failed (${res.status} ${res.statusText})`
  try {
    const body = (await res.json()) as { detail?: string }
    if (body.detail) {
      message = body.detail
    }
  } catch {
    // Ignore JSON parse errors
  }
  return message
}

async function parseResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    throw new Error(await parseError(res))
  }

  return res.json() as Promise<T>
}

export async function health(): Promise<HealthResponse> {
  const res = await fetch('/api/healthz')
  return parseResponse<HealthResponse>(res)
}

export async function register(email: string, password: string): Promise<AuthResponse> {
  const res = await fetch('/api/auth/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  })
  return parseResponse<AuthResponse>(res)
}

export async function login(email: string, password: string): Promise<AuthResponse> {
  const res = await fetch('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  })
  return parseResponse<AuthResponse>(res)
}

export async function me(): Promise<UserInfo> {
  const res = await authFetch('/api/auth/me')
  return parseResponse<UserInfo>(res)
}

export async function upload(file: File): Promise<UploadResponse> {
  const formData = new FormData()
  formData.append('file', file)

  const res = await authFetch('/api/upload', {
    method: 'POST',
    body: formData,
  })
  return parseResponse<UploadResponse>(res)
}

export async function listDocuments(): Promise<DocumentInfo[]> {
  const res = await authFetch('/api/documents')
  return parseResponse<DocumentInfo[]>(res)
}

export async function deleteDocument(id: string): Promise<void> {
  const res = await authFetch(`/api/documents/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  })
  if (!res.ok) {
    throw new Error(await parseError(res))
  }
}

export async function search(req: SearchRequest): Promise<SearchResponse> {
  const res = await authFetch('/api/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  return parseResponse<SearchResponse>(res)
}

export async function ask(req: AskRequest): Promise<AskResponse> {
  const res = await authFetch('/api/ask', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  return parseResponse<AskResponse>(res)
}
