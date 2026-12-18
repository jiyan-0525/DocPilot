# 2026-12-18 — Full-Stack Azure Deployment (Container Apps + ACI pgvector)

## Summary

DocPilot has been containerized and deployed end-to-end on Microsoft Azure under
an **Azure for Students** subscription in `germanywestcentral` (resource group
`rg-docpilot`). The live deployment runs the full stack—React/Vite Web UI behind
Nginx, Go API gateway, Python FastAPI RAG service, and PostgreSQL 16 with
`pgvector`—and was verified end-to-end over HTTPS across `/api/healthz`,
`/api/upload`, `/api/search`, and `/api/ask`.

## Deployed Architecture

```text
Browser / Client
       │ HTTPS
       ▼
docpilot-web (Azure Container Apps, Nginx 1.27 + Vite build)
  ├── /          → Static React SPA
  └── /api/*     → Reverse proxy to Go API (HTTPS)
       │
       ▼
docpilot-api (Azure Container Apps, Go 1.26 gateway, :8080)
  └── validates PDFs, forwards /healthz, /upload, /documents, /search, /ask
       │ HTTPS
       ▼
docpilot-rag (Azure Container Apps, Python 3.14 + FastAPI + uv, :8000)
  ├── EMBEDDING_PROVIDER=local (1536-dim LocalHashEmbeddingProvider)
  ├── LLM_PROVIDER=gemini / LLM_MODEL=gemini-3.1-flash-lite
  └── SQLAlchemy + psycopg
       │ TCP :5432
       ▼
docpilot-pg (Azure Container Instances, pgvector/pgvector:pg16)
  └── documents + document_chunks (vector(1536), ivfflat cosine index)
```

### Azure Resources (`rg-docpilot`, `germanywestcentral`)

| Resource | Service | Role |
| --- | --- | --- |
| `docpilotacr2026de` | Azure Container Registry (Basic) | Stores `docpilot-web`, `docpilot-api`, and `docpilot-rag` images |
| `docpilot-env` | Azure Container Apps Environment | Hosts the 3 HTTP microservices (Consumption, scale-to-zero) |
| `docpilot-web` | Azure Container App | Public HTTPS entrypoint (`*.azurecontainerapps.io`) |
| `docpilot-api` | Azure Container App | Go HTTP gateway (`0.25` vCPU / `0.5Gi`) |
| `docpilot-rag` | Azure Container App | Python FastAPI RAG service (`0.5` vCPU / `1.0Gi`) |
| `docpilot-pg` | Azure Container Instance | PostgreSQL 16 + `pgvector` (`1` vCPU / `1.5Gi`, port `5432`) |

### Why Azure Container Registry (ACR) Instead of Docker Hub

- **Enterprise alignment:** Using a private Azure Container Registry is the
  standard production pattern for Azure workloads rather than pulling
  application images from public Docker Hub.
- **Faster & more reliable pulls:** `docpilotacr2026de` is co-located with
  `docpilot-env` in `germanywestcentral`, providing low-latency private pulls
  without hitting Docker Hub's free-tier rate limits.

## What Changed in the Repository

- **`Dockerfile.api`** — Multi-stage build (`golang:1.26-alpine` → `alpine:3.21`)
  compiling a static `docpilot-api` binary listening on `PORT` (default `8080`).
- **`Dockerfile.rag`** — Based on `ghcr.io/astral-sh/uv:python3.14-bookworm-slim`,
  installing runtime dependencies via `uv sync --frozen --no-dev`, copying
  `migrations/`, and running `uvicorn docpilot.main:app --host 0.0.0.0 --port 8000`.
- **`Dockerfile.web` & `web/nginx.conf.template`** — Multi-stage build
  (`node:22-alpine` → `nginx:1.27-alpine`). Nginx substitutes `${API_UPSTREAM}` at
  container startup, proxies `/api/` to the Go API with `proxy_ssl_server_name on`
  and `client_max_body_size 25m`, and serves SPA fallback routes.
- **`.dockerignore`** — Excludes `.git`, `.venv`, `uploads`, `web/node_modules`,
  `web/dist`, `docs`, and `tests` from Docker build contexts.

## Issues Encountered & Solutions

### 1. Subscription Region Policy & Unregistered Resource Providers
- **Issue:** On a fresh Azure for Students subscription, `Microsoft.App`,
  `Microsoft.ContainerRegistry`, `Microsoft.DBforPostgreSQL`,
  `Microsoft.OperationalInsights`, and `Microsoft.ContainerInstance` were all
  `NotRegistered`, and an Azure Policy restricted deployments to 5 EU regions:
  `germanywestcentral`, `francecentral`, `austriaeast`, `swedencentral`, and
  `italynorth`.
- **Fix:** Registered all required providers via `az provider register --wait`
  and selected `germanywestcentral` as the primary region.

### 2. ACR Tasks Disabled on Azure for Students
- **Issue:** `az acr build` failed with `TasksOperationsNotAllowed` because ACR
  cloud builds are disabled on Student subscriptions.
- **Fix:** Built `linux/amd64` images locally with `docker build`, authenticated
  via `az acr login`, and pushed directly to `docpilotacr2026de.azurecr.io`.

### 3. Docker 29 Legacy Builder Mixed OCI/v2s2 Manifest Rejected by ACA
- **Issue:** Initial `az containerapp create` revisions failed with:
  `unsupported MIME type for compression: "application/vnd.docker.image.rootfs.diff.tar.gzip"`.
  Inspecting the manifest via `az acr manifest show` revealed that Docker 29's
  legacy builder (without `buildx`) emitted an OCI manifest
  (`application/vnd.oci.image.manifest.v1+json`) containing one layer tagged
  with the legacy Docker MIME type (`application/vnd.docker.image.rootfs.diff.tar.gzip`).
  Even `skopeo copy --format v2s2` rejected the mixed manifest.
- **Fix:** Normalized the manifest JSON directly against the ACR Registry v2 API
  (replacing the single mismatched layer `mediaType` with
  `application/vnd.oci.image.layer.v1.tar+gzip`) and pushed the clean manifests
  as `:v2` without re-uploading any blobs. All three Container Apps provisioned
  immediately afterward.

### 4. PostgreSQL Flexible Server Capacity Limits & ACA Express Constraints
- **Issue:** Provisioning `Standard_B1ms` PostgreSQL Flexible Server failed
  across all 5 allowed EU regions:
  - `germanywestcentral`: `LocationRestricted`
  - `francecentral`, `austriaeast`, `italynorth`: `SkuNotAvailable`
  - `swedencentral`: `CapacityNotAvailable` (after ~17 minutes)
  Attempting to run `pgvector/pgvector:pg16` inside `docpilot-env` also hit
  Express-environment constraints (`ExpressTcpIngressNotSupported` and
  `ExpressSidecarContainersNotSupported`).
- **Fix:** Deployed `docker.io/pgvector/pgvector:pg16` on **Azure Container
  Instances** (`docpilot-pg`) in `germanywestcentral`, initialized the schema
  with `migrations/001_init.sql` (verifying `documents` and `document_chunks`
  tables plus the `vector` extension), and configured `docpilot-rag`'s
  `database-url` secret to connect to it.

### 5. Cross-App Routing in ACA Express Environment
- **Issue:** In the Express ACA environment, bare service hostnames (e.g.
  `http://docpilot-api`) did not resolve in DNS, causing Nginx startup to fail
  with `host not found in upstream "docpilot-api"`, while `internal`-ingress
  apps were unreachable through the public gateway FQDN (`404 {"error":"Not found"}`).
- **Fix:** Enabled HTTPS ingress (`--type external`) on `docpilot-api` and
  `docpilot-rag` and pointed `API_UPSTREAM` and `RAG_BASE_URL` at their
  respective `https://*.azurecontainerapps.io` FQDNs.

### 6. Connecting Gemini LLM & Deprecated `gemini-2.5-*` Models
- **Issue:** Switching from `LLM_PROVIDER=local` to `gemini` hit model
  deprecation (`gemini-2.5-flash` / `gemini-2.5-flash-lite` return `404` for new
  users on Google's OpenAI-compatible endpoint).
- **Fix:** Probed `https://generativelanguage.googleapis.com/v1beta/openai/models`
  and `/chat/completions`, verified `gemini-3.1-flash-lite` responds cleanly,
  and configured it at runtime on the `docpilot-rag` Container App (overriding
  the code fallback in `src/docpilot/services/qa_service.py`).

## Live LLM Configuration (Where It Is Set)

The active LLM is configured directly on the **`docpilot-rag`** Azure Container
App in resource group **`rg-docpilot`** (no image rebuild required):

- **Model:** `gemini-3.1-flash-lite`
- **Endpoint:** `https://generativelanguage.googleapis.com/v1beta/openai/chat/completions`
  (default for `LLM_PROVIDER=gemini` in `src/docpilot/services/qa_service.py`)
- **Container App Secret (`docpilot-rag`):**
  - `gemini-api-key` — stores the Gemini API key securely in Azure Container Apps
- **Container App Environment Variables (`docpilot-rag`):**
  - `LLM_PROVIDER=gemini`
  - `LLM_MODEL=gemini-3.1-flash-lite`
  - `GEMINI_API_KEY=secretref:gemini-api-key`
  - `EMBEDDING_PROVIDER=local`

> Note: `src/docpilot/services/qa_service.py` still has `gemini-2.5-flash` as
> its hardcoded fallback in `_DEFAULT_MODELS["gemini"]`, which is overridden at
> runtime by `LLM_MODEL=gemini-3.1-flash-lite` on Azure.

Commands used to configure it:

```bash
az containerapp secret set -n docpilot-rag -g rg-docpilot \
  --secrets "gemini-api-key=<YOUR_GEMINI_API_KEY>"

az containerapp update -n docpilot-rag -g rg-docpilot \
  --set-env-vars \
    "LLM_PROVIDER=gemini" \
    "LLM_MODEL=gemini-3.1-flash-lite" \
    "GEMINI_API_KEY=secretref:gemini-api-key"
```

## End-to-End Verification

Verified against the live Web UI URL
(`https://docpilot-web.yellowdesert-2b956663.germanywestcentral.azurecontainerapps.io`):

1. **`GET /`** → `200 OK` (`text/html`, Vite SPA served by Nginx).
2. **`GET /api/healthz`** → `200 OK` (`{"rag":"ok","status":"ok"}`), confirming
   Web → Go API → Python RAG connectivity.
3. **`POST /api/upload`** → `200 OK` with a test PDF (`pages: 1`, `chunks: 1`,
   `embedded: true`, `document_id` persisted in PostgreSQL).
4. **`POST /api/search`** → `200 OK` (`mode: "vector"`, `hits: 1`,
   `top_score: 0.472866`) via `pgvector` cosine distance.
5. **`POST /api/ask` (local mode)** → `200 OK` (`grounded: true`) returning the
   extracted answer with page citation `[p. 1]`.
6. **`POST /api/ask` (Gemini `gemini-3.1-flash-lite`)** → `200 OK`
   (`grounded: true`) against an uploaded multi-page PDF (`en.subject.pdf`),
   returning a structured bulleted answer with inline `[p. 14]` citations.

## Operations & Next Steps

### Switch LLM Model or Provider Later
```bash
az containerapp update -n docpilot-rag -g rg-docpilot \
  --set-env-vars "LLM_PROVIDER=gemini" "LLM_MODEL=<NEW_MODEL_ID>"
```

### Production Hardening (Future)
- Migrate `docpilot-pg` to a managed PostgreSQL + `pgvector` service (or mount
  persistent storage) so uploaded documents survive container restarts.
- Install Docker `buildx` locally or configure GitHub Actions CI/CD to build
  clean OCI images automatically on push.
- Move `docpilot-api` and `docpilot-rag` to private networking inside a
  standard (non-Express) VNet-integrated Container Apps environment.

### Pause / Resume PostgreSQL (Save Student Credits)
The three Container Apps scale to zero automatically when idle, while
`docpilot-pg` (ACI) runs 24/7. Pause it when not in use to stop ACI billing:

```bash
az container stop -g rg-docpilot -n docpilot-pg   # Pause billing
az container start -g rg-docpilot -n docpilot-pg  # Resume running
```

> Note: Because `docpilot-pg` uses ephemeral container storage, stopping and
> starting it resets the database; re-apply `migrations/001_init.sql` and
> re-upload PDFs after resuming.

### Teardown (Save Student Credits)
```bash
az group delete --name rg-docpilot --yes --no-wait
```
