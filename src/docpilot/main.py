import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, File, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from docpilot.db import (
    SessionLocal,
    delete_document,
    get_db,
    init_db,
    list_documents,
    save_document,
)
from docpilot.services.embedding_service import get_embedding_provider
from docpilot.services.pdf_service import extract_page_chunks
from docpilot.services.qa_service import answer_question
from docpilot.services.retrieval_service import RetrievalMode, retrieve_chunks


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    if os.getenv("DATABASE_URL"):
        init_db()
    yield


app = FastAPI(lifespan=lifespan)

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)
    document_id: str | None = None
    mode: RetrievalMode = "vector"


class SearchHit(BaseModel):
    chunk_id: int
    document_id: str
    filename: str
    chunk_index: int
    page_number: int
    section: str
    content: str
    score: float


class SearchResponse(BaseModel):
    query: str
    mode: RetrievalMode
    results: list[SearchHit]

class DocumentInfo(BaseModel):
    id: str
    filename: str
    status: str
    chunk_count: int
    created_at: datetime

def require_db() -> Iterator[Session]:
    if not os.getenv("DATABASE_URL"):
        raise HTTPException(
            status_code=503,
            detail="Database persistence is not enabled (DATABASE_URL is not set).",
        )
    yield from get_db()


@app.get("/documents", response_model=list[DocumentInfo])
def get_documents(
    session: Annotated[Session, Depends(require_db)],
) -> list[DocumentInfo]:
    rows = list_documents(session)
    return [
        DocumentInfo(
            id=doc.id,
            filename=doc.filename,
            status=doc.status,
            chunk_count=chunk_count,
            created_at=doc.created_at,
        )
        for doc, chunk_count in rows
    ]


@app.delete("/documents/{document_id}", status_code=204)
def remove_document(
    document_id: str,
    session: Annotated[Session, Depends(require_db)],
) -> Response:
    document = delete_document(session, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    session.commit()

    # Best-effort cleanup of the local PDF file if it sits inside UPLOAD_DIR.
    if document.storage_path:
        path = Path(document.storage_path).resolve()
        if path.is_relative_to(UPLOAD_DIR.resolve()) and path.exists():
            path.unlink(missing_ok=True)

    return Response(status_code=204)

@app.get("/")
def root():
    return {"message": "DocPilot API is running"}


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post("/upload")
async def upload_pdf(file: Annotated[UploadFile, File(...)]):
    filename = Path(file.filename or "").name
    if not filename or filename in {".", ".."}:
        raise HTTPException(status_code=400, detail="Invalid filename")

    filepath = UPLOAD_DIR / filename
    if not filepath.resolve().is_relative_to(UPLOAD_DIR.resolve()):
        raise HTTPException(status_code=400, detail="Invalid filename")
    content = await file.read()
    await asyncio.to_thread(filepath.write_bytes, content)

    pages, text, page_chunks = extract_page_chunks(str(filepath))

    # Persist document + chunks (and embeddings when an embedding provider is
    # active) via SQLAlchemy only when DATABASE_URL is configured, so the
    # service still runs without a database.
    document_id = None
    embedded = False
    if os.getenv("DATABASE_URL"):
        provider = get_embedding_provider()
        embeddings = (
            provider.embed_texts([content for _page, content in page_chunks])
            if provider is not None
            else None
        )
        with SessionLocal() as session:
            document = save_document(
                session,
                filename=filename,
                storage_path=str(filepath),
                page_chunks=page_chunks,
                embeddings=embeddings,
            )
            session.commit()
            document_id = document.id
            embedded = embeddings is not None

    return {
        "filename": filename,
        "saved_to": str(filepath),
        "pages": pages,
        "chunks": len(page_chunks),
        "preview": text[:500],
        "document_id": document_id,
        "embedded": embedded,
    }


@app.post("/search", response_model=SearchResponse)
def search_documents(
    payload: SearchRequest,
    session: Annotated[Session, Depends(require_db)],
) -> SearchResponse:
    try:
        hits = retrieve_chunks(
            session,
            payload.query,
            top_k=payload.top_k,
            document_id=payload.document_id,
            mode=payload.mode,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return SearchResponse(
        query=payload.query,
        mode=payload.mode,
        results=[SearchHit(**asdict(hit)) for hit in hits],
    )


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)
    document_id: str | None = None
    mode: RetrievalMode = "vector"


class CitationResponse(BaseModel):
    document_id: str
    filename: str
    page_number: int
    section: str
    label: str


class AskResponse(BaseModel):
    question: str
    answer: str
    citations: list[CitationResponse]
    sources: list[SearchHit]
    grounded: bool
    mode: RetrievalMode


@app.post("/ask", response_model=AskResponse)
def ask_question(
    payload: AskRequest,
    session: Annotated[Session, Depends(require_db)],
) -> AskResponse:
    try:
        result = answer_question(
            session,
            payload.question,
            top_k=payload.top_k,
            document_id=payload.document_id,
            mode=payload.mode,
        )
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"LLM request failed: {exc}") from exc

    return AskResponse(
        question=result.question,
        answer=result.answer,
        citations=[CitationResponse(**asdict(c)) for c in result.citations],
        sources=[SearchHit(**asdict(hit)) for hit in result.sources],
        grounded=result.grounded,
        mode=result.mode,
    )
