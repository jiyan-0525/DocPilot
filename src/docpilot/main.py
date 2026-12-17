import asyncio
import os
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from docpilot.db import SessionLocal, get_db, save_document
from docpilot.services.embedding_service import get_embedding_provider
from docpilot.services.pdf_service import extract_page_chunks
from docpilot.services.retrieval_service import RetrievalMode, retrieve_chunks

app = FastAPI()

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


def require_db() -> Iterator[Session]:
    if not os.getenv("DATABASE_URL"):
        raise HTTPException(
            status_code=503,
            detail="Database persistence is not enabled (DATABASE_URL is not set).",
        )
    yield from get_db()


@app.get("/")
def root():
    return {"message": "DocPilot API is running"}


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post("/upload")
async def upload_pdf(file: Annotated[UploadFile, File(...)]):
    filepath = UPLOAD_DIR / file.filename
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
                filename=file.filename,
                storage_path=str(filepath),
                page_chunks=page_chunks,
                embeddings=embeddings,
            )
            session.commit()
            document_id = document.id
            embedded = embeddings is not None

    return {
        "filename": file.filename,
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
