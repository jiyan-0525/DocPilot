# 2026-12-17 — Phase 4: Embeddings and pgvector Retrieval

## Summary

Phase 4 has been implemented in the Python RAG service. Uploaded PDF chunks are
now embedded into 1536-dimension vectors and stored in `document_chunks.embedding`
when `DATABASE_URL` is configured, and a new `POST /search` endpoint performs
top-k retrieval (semantic cosine search via pgvector or keyword overlap)
returning chunks with their source page numbers and document metadata.

## What Changed

### Dependencies (`pyproject.toml`, `uv.lock`)

- Declared `httpx` explicitly via `uv add httpx` for calling OpenAI-compatible
  `/embeddings` endpoints.

### Embedding service (`src/docpilot/services/embedding_service.py`)

- Defined `EMBEDDING_DIMENSIONS = 1536` (matching `vector(1536)` in
  `migrations/001_init.sql`) and an `EmbeddingProvider` protocol.
- `OpenAICompatibleEmbeddingProvider` — calls `POST {base_url}/embeddings`
  using `httpx` (compatible with Scaleway Generative APIs, OpenAI, and local
  OpenAI-compatible servers like Ollama/vLLM), supports batching, sorts results
  by `index`, and validates vector dimensionality.
- `LocalHashEmbeddingProvider` — deterministic, dependency-free 1536-dim
  L2-normalized feature-hashing embedder (unigrams + bigrams) used as the
  offline default for local development and tests when no API key is set.
- `get_embedding_provider()` — resolves the active provider from environment
  variables (`EMBEDDING_PROVIDER`, `EMBEDDING_API_KEY` / `SCW_SECRET_KEY` /
  `OPENAI_API_KEY`, `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL`,
  `EMBEDDING_SEND_DIMENSIONS`).

### Database & retrieval layer (`src/docpilot/db.py`, `src/docpilot/services/retrieval_service.py`)

- Extended `save_document()` with an optional `embeddings` parameter. When
  provided, it validates the length against `page_chunks`, stores each chunk's
  vector in `document_chunks.embedding`, and sets `document.status = "indexed"`.
  When omitted, existing behavior (`embedding = NULL`, `status = "extracted"`)
  is preserved.
- Added `search_chunks_by_vector()` using pgvector's native
  `cosine_distance` (`<=>`) on PostgreSQL, with an in-Python cosine similarity
  fallback on SQLite for fast unit tests. Supports optional `document_id`
  filtering.
- Added `search_chunks_by_keyword()` for case-insensitive term-overlap search
  with optional `document_id` filtering.
- Added `retrieve_chunks()` in `src/docpilot/services/retrieval_service.py`,
  returning structured `RetrievedChunk` results (`chunk_id`, `document_id`,
  `filename`, `chunk_index`, `page_number`, `section`, `content`, `score`).

### FastAPI endpoints (`src/docpilot/main.py`)

- `POST /upload` — when `DATABASE_URL` is set, computes chunk embeddings via
  `get_embedding_provider()` (unless disabled with `EMBEDDING_PROVIDER=none`),
  persists them alongside the document and chunks, and includes
  `"embedded": true|false` in the response.
- `POST /search` — accepts `{"query", "top_k", "document_id", "mode"}`
  (`mode` is `"vector"` or `"keyword"`, `top_k` defaults to `5`), uses
  `Depends(require_db)` -> `get_db()`, returns ranked chunks with page numbers,
  and returns `503` if `DATABASE_URL` is not configured.

### Tests (`tests/`)

- `tests/test_embedding_service.py` — tests `LocalHashEmbeddingProvider`
  (dimensions, normalization, similarity ranking, empty input),
  `OpenAICompatibleEmbeddingProvider` (mocked HTTP transport, index ordering,
  dimension validation), and `get_embedding_provider()` env selection.
- `tests/test_retrieval.py` — tests `save_document()` with embeddings and
  length validation, vector and keyword retrieval ranking, page-number
  preservation, `document_id` filtering, and `POST /search` (both `200` and
  `503` when `DATABASE_URL` is unset).

## How to Use

```bash
docker compose up -d postgres
docker compose exec -T postgres psql -U docpilot -d docpilot < migrations/001_init.sql
export DATABASE_URL=postgresql+psycopg://docpilot:docpilot_password@localhost:5432/docpilot

# Optional: use Scaleway Generative APIs instead of the default local embedder
# export EMBEDDING_PROVIDER=scaleway
# export SCW_SECRET_KEY=<your-key>
# export EMBEDDING_MODEL=qwen3-embedding-8b

uv sync
uv run uvicorn docpilot.main:app --port 8000 --reload
```

Upload a PDF and search it:

```bash
curl -F "file=@sample.pdf" http://localhost:8000/upload

curl -X POST http://localhost:8000/search \
  -H "Content-Type: application/json" \
  -d '{"query": "What are the evaluation criteria?", "top_k": 3, "mode": "vector"}'
```

## Verification (2026-12-17)

- `uv run pytest -q` — **13 passed**.
- `uv run ruff check` — clean on all new and modified modules (`db.py`,
  `embedding_service.py`, `retrieval_service.py`, `tests/`). Only the 2
  pre-existing findings in `src/docpilot/main.py` (`File(...)` default and
  blocking `open` in `upload_pdf`) remain.
- **End-to-end on PostgreSQL 16 + pgvector** (Docker): applied
  `migrations/001_init.sql`, uploaded a generated 3-page PDF via `POST /upload`
  (`embedded: true`), and verified that `POST /search` with both `mode: "vector"`
  (native pgvector `<=>`) and `mode: "keyword"` returned the expected top-ranked
  chunk and page number.

## Next Steps

- Phase 5: implement `POST /ask` (retrieve -> evidence check -> LLM generation
  -> `[p. X, Section]` citations and refusal when evidence is missing).
- Phase 2: turn `cmd/api/main.go` into an HTTP server with `POST /documents`
  (PDF magic-byte and size validation, local storage, forwarding to Python).
