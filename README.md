<div align="center">

# 📄 DocPilot

**Upload a PDF, ask in natural language, get answers with page-numbered citations.**  

[![Go](https://img.shields.io/badge/Go-1.26+-00ADD8.svg?style=flat-square&logo=go&logoColor=white)](https://go.dev)
[![Python](https://img.shields.io/badge/Python-3.14-3776AB.svg?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688.svg?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![TypeScript](https://img.shields.io/badge/TypeScript-3178C6.svg?style=flat-square&logo=typescript&logoColor=white)](https://www.typescriptlang.org)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL%20%28pgvector%29-4169E1.svg?style=flat-square&logo=postgresql&logoColor=white)](https://github.com/pgvector/pgvector)
[![Docker](https://img.shields.io/badge/Docker-2496ED.svg?style=flat-square&logo=docker&logoColor=white)](https://www.docker.com)
[![Azure](https://img.shields.io/badge/Microsoft%20Azure-0078D4.svg?style=flat-square&logo=microsoftazure&logoColor=white)](https://azure.microsoft.com)
<!--[![Scaleway](https://img.shields.io/badge/Scaleway-4F0599?style=flat-square&logo=scaleway&logoColor=white)](https://www.scaleway.com)-->
<!--[![DigitalOcean](https://img.shields.io/badge/DigitalOcean-0080FF?style=flat-square&logo=digitalocean&logoColor=white)](https://www.digitalocean.com)-->

<!--*Go API • Python RAG • TypeScript web UI (planned) • PostgreSQL + pgvector • Docker • Scaleway*-->
<br />
<!-- ![DocPilot UI Overview](docs/images/ui-overview.png) -->
</div>
DocPilot is a RAG (retrieval-augmented generation) system for PDF documents. It combines a Go API gateway for upload validation and routing, a Python FastAPI service for PDF parsing, chunking, embeddings, retrieval, and question answering, a React/TypeScript web UI, and PostgreSQL with pgvector for semantic search. Every answer cites the page and section it came from, so you can verify the source instead of trusting the model.

> **Latest update — 18.12.2026:** DocPilot is containerized and deployed end-to-end on Microsoft Azure (Container Apps + ACI pgvector) with a GitHub Actions CI/CD pipeline (`.github/workflows/deploy.yml`). See [docs/AzureDeploy12-18.md](docs/AzureDeploy12-18.md), [docs/Embeddings12-17.md](docs/Embeddings12-17.md), and [docs/SQLAlchemy12-15.md](docs/SQLAlchemy12-15.md) for details.

## Overview

DocPilot is a portfolio project that demonstrates:

- Go backend development (HTTP API gateway, PDF validation, proxying)
- Python RAG services (parsing, chunking, embeddings, vector/keyword retrieval, QA with citations)
- React + TypeScript web UI (`web/`)
- PostgreSQL + pgvector for vector search
- Docker, CI/CD, and cloud deployment (Microsoft Azure)

## Demo

### Upload (working now)

```bash
curl -F "file=@sample.pdf" http://localhost:8000/upload
```

Response from a two-page test PDF:

```json
{
  "filename": "sample.pdf",
  "saved_to": "uploads/sample.pdf",
  "pages": 2,
  "chunks": 1,
  "preview": "DocPilot sample document. Page one describes the mandatory features.\nPage two lists evaluation criteria and forbidden rules.\n"
}
```

### Question answering (`POST /ask`)

```bash
curl -X POST http://localhost:8080/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "What are the mandatory features?", "top_k": 5, "mode": "vector"}'
```

Answers cite the page and section of every claim:

```text
Q: What are the mandatory features?

A: The project must implement user login and file upload [p. 1, Mandatory features].
   Evaluation focuses on error handling [p. 2, Evaluation criteria].
```

## Architecture

```text
User
 │
 ▼
React/TypeScript Web UI (web/)    upload, search, ask with citations
 │
 ▼
Go API (cmd/api)                  validation (%PDF-, size limit), proxy, auth (planned)
 │
 ▼
Python RAG Service (src/docpilot) parse, chunk, embed, retrieve, generate
 │
 ├── PostgreSQL + pgvector        document metadata, chunks, vectors
 ├── Local storage (uploads/)     raw PDFs (object storage later)
 └── LLM / embedding API          Gemini / Scaleway / OpenAI-compatible APIs (or local hash)
```

| Layer | Language | Responsibility |
| --- | --- | --- |
| Web UI | TypeScript (React + Vite) | Document upload, search, question entry, answer and citation display |
| API gateway | Go (`cmd/api`) | Public endpoints (`/healthz`, `/upload`, `/documents`, `/search`, `/ask`), PDF validation, proxying to Python |
| Ingestion worker | Go (`cmd/worker`) | Queue jobs: extract → chunk → embed → store (planned) |
| RAG service | Python (FastAPI) | PDF parsing, chunking, embeddings, retrieval, answer generation, citations |
| Data | PostgreSQL + pgvector | Metadata, chunks, cosine similarity search |

See [docs/DevPlan12-10.md](docs/DevPlan12-10.md) and [docs/archive/DEV_PLAN.md](docs/archive/DEV_PLAN.md) for the development plan and roadmap.

## Getting Started

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/) (for PostgreSQL + pgvector and Redis)
- [uv](https://docs.astral.sh/uv/) with Python 3.14
- Go 1.26+

### 1. Start the database and Redis

```bash
docker compose up -d
```

This starts PostgreSQL 16 with pgvector on port `5432` and Redis on port `6379`. The default development credentials are in `docker-compose.yml` and are for local use only.

Apply the schema and point the Python service at the database (persistence via SQLAlchemy is opt-in — if `DATABASE_URL` is unset, uploads are not stored in PostgreSQL):

```bash
docker compose exec -T postgres psql -U docpilot -d docpilot < migrations/001_init.sql
export DATABASE_URL=postgresql+psycopg://docpilot:docpilot_password@localhost:5432/docpilot
```

### 2. Run the Python RAG service

```bash
uv sync
uv run uvicorn docpilot.main:app --port 8000 --reload
```

Check it is running:

```bash
curl http://localhost:8000/healthz
# {"status":"ok"}
```

Upload a PDF:

```bash
curl -F "file=@sample.pdf" http://localhost:8000/upload
```

Uploaded files are saved to `uploads/`, which is git-ignored.

### 3. Run the Go API gateway

```bash
go run ./cmd/api
```

This starts the Go HTTP gateway on `:8080`, forwarding `/healthz`, `/upload`, `/documents`, `/search`, and `/ask` to the Python RAG service on `RAG_BASE_URL` (default `http://localhost:8000`).

### 4. Run the Web UI

```bash
cd web
npm install
npm run dev
```

### 5. Run checks

```bash
make check                                  # gofmt, go vet, go test
uv run ruff check && uv run pytest -q       # Python lint & tests
cd web && npm run lint && npm run build     # Web lint & production build
```

## Project Layout

```text
cmd/api/           Go API gateway entry point
cmd/cli/           CLI stub (connection to /ask planned)
cmd/worker/        Ingestion worker stub (planned)
internal/          Go packages (api, client, storage)
web/               React + TypeScript web UI (Vite)
src/docpilot/      Python RAG service (FastAPI)
migrations/        PostgreSQL schema
tests/             Python tests (pytest)
docs/              Development plan, dated notes (e.g. docs/AzureDeploy12-18.md), and archived plans
```

## Tech Stack

| Area | Technology |
| --- | --- |
| API | Go |
| Web UI | TypeScript (React + Vite) |
| RAG | Python + FastAPI |
| PDF parsing | PyMuPDF |
| Chunking | LangChain Text Splitters |
| Database | PostgreSQL + pgvector |
| ORM | SQLAlchemy (Python service; schema source of truth is `migrations/001_init.sql`) |
| Cloud | Microsoft Azure (Container Apps, Container Registry, Container Instances) |
| CI/CD | GitHub Actions (CI/CD) |
| Containers | Docker |

## Status

**Completed**

- Python FastAPI service (`/healthz`, `/upload`, `/search`, `/ask`)
- PDF upload with filename sanitization, local storage, text extraction, and page-numbered chunking
- SQLAlchemy + pgvector persistence (`src/docpilot/db.py`) when `DATABASE_URL` is set
- Vector & keyword retrieval and embeddings (`LocalHashEmbeddingProvider`, Scaleway, OpenAI-compatible)
- Question answering with page-numbered citations
- Go API gateway (`GET /healthz`, `POST /upload`, `POST /documents`, `POST /search`, `POST /ask`) with `%PDF-` magic-byte and size validation
- React + TypeScript web UI (`web/`)
- Containerization (`Dockerfile.api`, `Dockerfile.rag`, `Dockerfile.web`) and Azure Container Apps deployment + GitHub Actions CI/CD pipeline

**Planned / In progress**

- `GET /documents` listing endpoint
- Connect Go CLI (`cmd/cli`) to `/ask`
- Async ingestion worker (`cmd/worker`)
- Authentication
- A2A Server (`/.well-known/agent.json`, `message/send` exposing `/ask` with page-numbered citations)

See [docs/DevPlan12-10.md](docs/DevPlan12-10.md) and [docs/archive/DEV_PLAN.md](docs/archive/DEV_PLAN.md) for the full roadmap.
