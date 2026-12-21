"""Retrieval service for semantic (pgvector) and keyword chunk search."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session

from docpilot.db import (
    DocumentChunk,
    search_chunks_by_keyword,
    search_chunks_by_vector,
)
from docpilot.services.embedding_service import (
    EmbeddingProvider,
    get_embedding_provider,
)

RetrievalMode = Literal["vector", "keyword"]


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: int
    document_id: str
    filename: str
    chunk_index: int
    page_number: int
    section: str
    content: str
    score: float


def _to_retrieved_chunk(chunk: DocumentChunk, score: float) -> RetrievedChunk:
    filename = chunk.document.filename if chunk.document is not None else ""
    return RetrievedChunk(
        chunk_id=chunk.id,
        document_id=chunk.document_id,
        filename=filename,
        chunk_index=chunk.chunk_index,
        page_number=chunk.page_number,
        section=chunk.section,
        content=chunk.content,
        score=round(float(score), 6),
    )


def retrieve_chunks(
    session: Session,
    query: str,
    *,
    top_k: int = 5,
    document_id: str | None = None,
    user_id: str | None = None,
    mode: RetrievalMode = "vector",
    embedding_provider: EmbeddingProvider | None = None,
) -> list[RetrievedChunk]:
    """Retrieve the most relevant chunks for ``query`` with page numbers."""
    if not query.strip():
        return []

    if mode == "keyword":
        matches = search_chunks_by_keyword(
            session, query, top_k=top_k, document_id=document_id, user_id=user_id
        )
        return [_to_retrieved_chunk(chunk, score) for chunk, score in matches]

    if mode != "vector":
        raise ValueError(f"Unsupported retrieval mode: {mode!r}")

    provider = (
        embedding_provider
        if embedding_provider is not None
        else get_embedding_provider()
    )
    if provider is None:
        raise RuntimeError(
            "Vector search requires an embedding provider, but EMBEDDING_PROVIDER is disabled."
        )

    query_embedding = provider.embed_query(query)
    matches = search_chunks_by_vector(
        session, query_embedding, top_k=top_k, document_id=document_id, user_id=user_id
    )
    return [_to_retrieved_chunk(chunk, score) for chunk, score in matches]
