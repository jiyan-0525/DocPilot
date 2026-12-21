"""SQLAlchemy models and session helpers for DocPilot.

The tables here mirror ``migrations/001_init.sql`` (PostgreSQL + pgvector),
which remains the source of truth for the schema. This module does not
create the pgvector-specific schema (extension/index); apply the migration
to the database before using these models against PostgreSQL.
"""

import math
import os
import re
import uuid
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    create_engine,
    func,
    select,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    joinedload,
    mapped_column,
    relationship,
    sessionmaker,
)

DEFAULT_DATABASE_URL = (
    "postgresql+psycopg://docpilot:docpilot_password@localhost:5432/docpilot"
)
MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"


def get_database_url() -> str:
    return os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)


def _utcnow() -> datetime:
    return datetime.now(UTC)


engine = create_engine(get_database_url(), pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    """Apply idempotent SQL migrations when running against PostgreSQL."""
    if engine.dialect.name != "postgresql":
        return
    migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    with engine.begin() as conn:
        raw_conn = conn.connection.driver_connection
        if raw_conn is not None:
            for migration_file in migration_files:
                raw_conn.execute(migration_file.read_text(encoding="utf-8"))


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(
        Text, primary_key=True, default=lambda: str(uuid.uuid4())
    )
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        server_default=func.now(),
    )

    documents: Mapped[list[Document]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(
        Text, primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    doc_type: Mapped[str] = mapped_column(Text, nullable=False, default="subject_42")
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    # "extracted": text/chunks are stored, embeddings (Phase 4+) not yet.
    status: Mapped[str] = mapped_column(Text, nullable=False, default="extracted")
    error_message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        onupdate=_utcnow,
        server_default=func.now(),
    )

    user: Mapped[User | None] = relationship(back_populates="documents")
    chunks: Mapped[list[DocumentChunk]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (Index("idx_document_chunks_doc_id", "document_id"),)

    # BIGSERIAL on PostgreSQL (matching the migration); INTEGER on SQLite,
    # whose autoincrement only works for INTEGER PRIMARY KEY.
    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(nullable=False)
    page_number: Mapped[int] = mapped_column(nullable=False)
    section: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Filled in when embeddings are added (Phase 4+); NULL until then.
    embedding: Mapped[list[float] | None] = mapped_column(Vector(1536), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        server_default=func.now(),
    )

    document: Mapped[Document] = relationship(back_populates="chunks")


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a scoped database session."""
    with SessionLocal() as session:
        yield session


def create_user(
    session: Session,
    *,
    email: str,
    password_hash: str,
) -> User:
    """Persist a new User with a normalized lowercase email."""
    user = User(email=email.strip().lower(), password_hash=password_hash)
    session.add(user)
    session.flush()
    return user


def get_user_by_email(session: Session, email: str) -> User | None:
    """Return a User by case-insensitive email, or None if not found."""
    stmt = select(User).where(User.email == email.strip().lower())
    return session.scalar(stmt)


def save_document(
    session: Session,
    *,
    filename: str,
    storage_path: str,
    page_chunks: Sequence[tuple[int, str]],
    embeddings: Sequence[Sequence[float]] | None = None,
    user_id: str | None = None,
) -> Document:
    """Persist a Document and its ``(page_number, content)`` chunks.

    The caller owns the transaction (commit/rollback on ``session``).
    When ``embeddings`` is provided, it must match ``page_chunks`` in length;
    each chunk's ``embedding`` is populated and ``document.status`` is set to
    ``"indexed"``. Otherwise embeddings remain NULL and status is ``"extracted"``.
    """
    if embeddings is not None and len(embeddings) != len(page_chunks):
        raise ValueError(
            f"embeddings length ({len(embeddings)}) must match "
            f"page_chunks length ({len(page_chunks)})"
        )

    status = "indexed" if embeddings is not None else "extracted"
    document = Document(
        user_id=user_id,
        filename=filename,
        storage_path=storage_path,
        status=status,
    )
    for chunk_index, (page_number, content) in enumerate(page_chunks):
        vector = list(embeddings[chunk_index]) if embeddings is not None else None
        document.chunks.append(
            DocumentChunk(
                chunk_index=chunk_index,
                page_number=page_number,
                content=content,
                embedding=vector,
            )
        )
    session.add(document)
    session.flush()
    return document

def list_documents(
    session: Session,
    *,
    user_id: str | None = None,
) -> list[tuple[Document, int]]:
    """Return documents ordered newest first with their chunk count."""
    stmt = (
        select(Document, func.count(DocumentChunk.id).label("chunk_count"))
        .outerjoin(DocumentChunk, DocumentChunk.document_id == Document.id)
        .group_by(Document.id)
        .order_by(Document.created_at.desc())
    )
    if user_id is not None:
        stmt = stmt.where(Document.user_id == user_id)
    return [(doc, int(count)) for doc, count in session.execute(stmt).all()]


def delete_document(
    session: Session,
    document_id: str,
    *,
    user_id: str | None = None,
) -> Document | None:
    """Delete a document (and cascade-delete its chunks). Returns it or None."""
    document = session.get(Document, document_id)
    if document is None:
        return None
    if user_id is not None and document.user_id != user_id:
        return None
    session.delete(document)
    session.flush()
    return document

def _cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _to_float_list(raw: object) -> list[float]:
    if isinstance(raw, str):
        stripped = raw.strip().strip("[]")
        if not stripped:
            return []
        return [float(part) for part in stripped.split(",")]
    return [float(x) for x in raw]  # type: ignore[union-attr]


def search_chunks_by_vector(
    session: Session,
    query_embedding: Sequence[float],
    *,
    top_k: int = 5,
    document_id: str | None = None,
    user_id: str | None = None,
) -> list[tuple[DocumentChunk, float]]:
    """Return top-k ``(DocumentChunk, cosine_similarity)`` ordered by similarity.

    Uses pgvector's native ``cosine_distance`` (``<=>``) on PostgreSQL, and
    falls back to in-Python cosine similarity on non-PostgreSQL dialects (such
    as SQLite in unit tests).
    """
    if top_k <= 0:
        return []

    query_vec = [float(x) for x in query_embedding]
    bind = session.get_bind()
    dialect_name = bind.dialect.name if bind is not None else ""

    if dialect_name == "postgresql":
        distance = DocumentChunk.embedding.cosine_distance(query_vec)
        stmt = (
            select(DocumentChunk, distance.label("distance"))
            .options(joinedload(DocumentChunk.document))
            .where(DocumentChunk.embedding.is_not(None))
        )
        if user_id is not None:
            stmt = stmt.join(DocumentChunk.document).where(Document.user_id == user_id)
        if document_id is not None:
            stmt = stmt.where(DocumentChunk.document_id == document_id)
        stmt = stmt.order_by(distance).limit(top_k)
        rows = session.execute(stmt).all()
        return [(chunk, 1.0 - float(dist)) for chunk, dist in rows]

    # Fallback for SQLite / non-PostgreSQL test sessions.
    stmt = (
        select(DocumentChunk)
        .options(joinedload(DocumentChunk.document))
        .where(DocumentChunk.embedding.is_not(None))
    )
    if user_id is not None:
        stmt = stmt.join(DocumentChunk.document).where(Document.user_id == user_id)
    if document_id is not None:
        stmt = stmt.where(DocumentChunk.document_id == document_id)
    chunks = session.scalars(stmt).all()

    scored = [
        (chunk, _cosine_similarity(query_vec, _to_float_list(chunk.embedding)))
        for chunk in chunks
    ]
    scored.sort(key=lambda pair: pair[1], reverse=True)
    return scored[:top_k]


_WORD_RE = re.compile(r"[a-z0-9]+")


def search_chunks_by_keyword(
    session: Session,
    query: str,
    *,
    top_k: int = 5,
    document_id: str | None = None,
    user_id: str | None = None,
) -> list[tuple[DocumentChunk, float]]:
    """Return top-k ``(DocumentChunk, score)`` using case-insensitive term overlap."""
    if top_k <= 0:
        return []

    query_terms = set(_WORD_RE.findall(query.lower()))
    if not query_terms:
        return []

    stmt = select(DocumentChunk).options(joinedload(DocumentChunk.document))
    if user_id is not None:
        stmt = stmt.join(DocumentChunk.document).where(Document.user_id == user_id)
    if document_id is not None:
        stmt = stmt.where(DocumentChunk.document_id == document_id)
    chunks = session.scalars(stmt).all()

    scored: list[tuple[DocumentChunk, float]] = []
    for chunk in chunks:
        chunk_tokens = _WORD_RE.findall(chunk.content.lower())
        if not chunk_tokens:
            continue
        chunk_term_set = set(chunk_tokens)
        matched = query_terms & chunk_term_set
        if not matched:
            continue
        # Coverage of unique query terms plus mild term-frequency tie-breaker.
        coverage = len(matched) / len(query_terms)
        tf_bonus = sum(chunk_tokens.count(term) for term in matched) / (
            len(chunk_tokens) + 10.0
        )
        scored.append((chunk, coverage + tf_bonus))

    scored.sort(key=lambda pair: pair[1], reverse=True)
    return scored[:top_k]
