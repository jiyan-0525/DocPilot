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
</div>
DocPilot is a RAG (retrieval-augmented generation) system for PDF documents. It combines a Go API gateway for upload validation and routing, a Python FastAPI service for PDF parsing, chunking, embeddings, retrieval, and question answering, a React/TypeScript web UI, and PostgreSQL with pgvector for semantic search. Every answer cites the page and section it came from, so you can verify the source instead of trusting the model.

## Overview

DocPilot is a portfolio project that demonstrates:

- Go backend development (HTTP API gateway, PDF validation, proxying)
- Python RAG services (parsing, chunking, embeddings, vector/keyword retrieval, QA with citations)
- React + TypeScript web UI (`web/`)
- PostgreSQL + pgvector for vector search
- Docker, CI/CD, and cloud deployment (Microsoft Azure)

## Screenshots

| Sign-in / Registration | RAG Workspace |
| --- | --- |
| ![DocPilot Sign-in](docs/images/ui-auth.jpg) | ![DocPilot Workspace](docs/images/ui-workspace.jpg) |

## Architecture

```mermaid
flowchart TD
    User["User (Browser)"] --> Web["React / TypeScript Web UI (web/) - Login, Upload, Search, Ask"]
    Web -->|"HTTPS /api/*"| Go["Go API Gateway (cmd/api) - PDF Validation, Rate Limit, Proxy"]
    Go -->|"HTTP + Bearer JWT"| Py["Python RAG Service (src/docpilot) - JWT Auth, PyMuPDF, Chunking, QA"]
    Py --> DB[("PostgreSQL + pgvector - Users, Documents, Vector Chunks")]
    Py --> Store["Local Storage (uploads/) - Raw PDFs"]
    Py --> LLM["LLM & Embedding APIs - Gemini, OpenAI-compatible, Local Hash"]
```

| Layer | Language | Responsibility |
| --- | --- | --- |
| Web UI | TypeScript (React + Vite) | Login/register, document upload, search, question entry, answer and citation display |
| API gateway | Go (`cmd/api`) | Public endpoints (`/healthz`, `/auth/*`, `/upload`, `/documents`, `/search`, `/ask`), PDF validation, per-IP rate limiting, proxying to Python |
| RAG service | Python (FastAPI) | User auth (JWT + Argon2), PDF parsing, chunking, embeddings, retrieval, answer generation, citations |
| Data | PostgreSQL + pgvector | Users, metadata, chunks, cosine similarity search |

## Getting Started

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/) (for PostgreSQL + pgvector)
- [uv](https://docs.astral.sh/uv/) with Python 3.14
- Go 1.26+

### 1. Start the database

```bash
docker compose up -d
```

This starts PostgreSQL 16 with pgvector on port `5432`. The default development credentials are in `docker-compose.yml` and are for local use only.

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
DocPilot/
├── cmd/api/main.go                      # Go API gateway entry point
├── internal/
│   ├── api/
│   │   ├── server.go                    # HTTP routes, PDF validation & proxy
│   │   └── ratelimit.go                 # Per-IP fixed-window rate limiter
│   └── client/rag.go                    # Typed HTTP client for Python RAG
├── src/docpilot/
│   ├── main.py                          # FastAPI endpoints (/auth/*, /upload, /documents, /search, /ask)
│   ├── db.py                            # SQLAlchemy models & pgvector queries
│   └── services/
│       ├── auth_service.py              # Argon2 password hashing & HS256 JWT
│       ├── pdf_service.py               # PyMuPDF extraction & page-aware chunking
│       ├── embedding_service.py         # Embedding providers (local / Scaleway / OpenAI-compatible)
│       ├── retrieval_service.py         # Vector & keyword chunk retrieval
│       └── qa_service.py                # Grounded QA & page-numbered citations
├── web/src/
│   ├── App.tsx                          # Main workspace & auth state
│   ├── api.ts                           # Typed API client & JWT token handling
│   └── components/
│       ├── AuthPanel.tsx                # Login & registration form
│       ├── AskPanel.tsx                 # QA panel with inline citations
│       └── SearchPanel.tsx              # Vector & keyword search panel
├── migrations/
│   ├── 001_init.sql                     # documents & document_chunks (pgvector)
│   └── 002_users.sql                    # users table & per-user document ownership
├── tests/                               # Python pytest suite
├── docs/                                # Architecture/deployment notes & screenshots
├── Dockerfile.{api,rag,web}             # Multi-stage container builds
└── .github/workflows/deploy.yml         # CI checks & Azure Container Apps deploy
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

## Features

- Python FastAPI service (`/healthz`, `/auth/register`, `/auth/login`, `/auth/me`, `/upload`, `/documents`, `/search`, `/ask`)
- Multi-user JWT authentication (`PyJWT` + Argon2 via `pwdlib`) and per-user document/search isolation (`migrations/002_users.sql`)
- PDF upload with filename sanitization, local storage, text extraction, and page-numbered chunking
- SQLAlchemy + pgvector persistence (`src/docpilot/db.py`) when `DATABASE_URL` is set
- Vector & keyword retrieval and embeddings (`LocalHashEmbeddingProvider`, Scaleway, OpenAI-compatible)
- Question answering with page-numbered citations
- Go API gateway (`GET /healthz`, `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, `POST /upload`, `POST /documents`, `GET /documents`, `DELETE /documents/{id}`, `POST /search`, `POST /ask`) with `%PDF-` magic-byte/size validation and per-IP rate limiting
- React + TypeScript web UI (`web/`) with login/register screen and token management
- Containerization (`Dockerfile.api`, `Dockerfile.rag`, `Dockerfile.web`) and Azure Container Apps deployment + GitHub Actions CI/CD pipeline
