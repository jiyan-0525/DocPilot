import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from docpilot.db import Base, Document, User, save_document
from docpilot.main import app, get_current_user, require_db
from docpilot.services.embedding_service import LocalHashEmbeddingProvider
from docpilot.services.retrieval_service import retrieve_chunks


def _sqlite_session() -> Session:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return Session(engine)


def test_save_document_with_embeddings_marks_indexed_and_validates_length():
    session = _sqlite_session()
    provider = LocalHashEmbeddingProvider()
    chunks = [(1, "Page one content"), (2, "Page two content")]
    vectors = provider.embed_texts([text for _, text in chunks])

    document = save_document(
        session,
        filename="indexed.pdf",
        storage_path="uploads/indexed.pdf",
        page_chunks=chunks,
        embeddings=vectors,
    )
    session.commit()

    stored = session.get(Document, document.id)
    assert stored is not None
    assert stored.status == "indexed"
    assert len(stored.chunks) == 2
    assert all(c.embedding is not None for c in stored.chunks)

    with pytest.raises(ValueError, match="embeddings length"):
        save_document(
            session,
            filename="bad.pdf",
            storage_path="uploads/bad.pdf",
            page_chunks=chunks,
            embeddings=vectors[:1],
        )


def test_vector_retrieval_ranks_relevant_chunk_and_preserves_page_number():
    session = _sqlite_session()
    provider = LocalHashEmbeddingProvider()

    doc1_chunks = [
        (1, "Mandatory features require user authentication and PDF upload."),
        (2, "Evaluation criteria focus on error handling and unit test coverage."),
        (3, "Forbidden rules disallow global mutable state and external forks."),
    ]
    doc1 = save_document(
        session,
        filename="subject.pdf",
        storage_path="uploads/subject.pdf",
        page_chunks=doc1_chunks,
        embeddings=provider.embed_texts([text for _, text in doc1_chunks]),
    )

    doc2_chunks = [
        (1, "Resume highlights Go, Python, PostgreSQL, and Kubernetes experience."),
    ]
    doc2 = save_document(
        session,
        filename="resume.pdf",
        storage_path="uploads/resume.pdf",
        page_chunks=doc2_chunks,
        embeddings=provider.embed_texts([text for _, text in doc2_chunks]),
    )
    session.commit()

    hits = retrieve_chunks(
        session,
        "What are the evaluation criteria and unit test coverage?",
        top_k=2,
        mode="vector",
        embedding_provider=provider,
    )
    assert len(hits) == 2
    assert hits[0].document_id == doc1.id
    assert hits[0].filename == "subject.pdf"
    assert hits[0].page_number == 2
    assert "Evaluation criteria" in hits[0].content
    assert hits[0].score > hits[1].score

    filtered_hits = retrieve_chunks(
        session,
        "PostgreSQL experience",
        top_k=5,
        document_id=doc2.id,
        mode="vector",
        embedding_provider=provider,
    )
    assert len(filtered_hits) == 1
    assert filtered_hits[0].document_id == doc2.id
    assert filtered_hits[0].page_number == 1


def test_keyword_retrieval_ranks_matching_chunks_and_filters_by_document():
    session = _sqlite_session()

    doc = save_document(
        session,
        filename="guide.pdf",
        storage_path="uploads/guide.pdf",
        page_chunks=[
            (1, "Introduction to DocPilot architecture."),
            (4, "pgvector cosine distance operator for semantic search."),
        ],
    )
    session.commit()

    hits = retrieve_chunks(
        session,
        "pgvector cosine search",
        top_k=3,
        document_id=doc.id,
        mode="keyword",
    )
    assert len(hits) == 1
    assert hits[0].page_number == 4
    assert hits[0].filename == "guide.pdf"


def test_search_endpoint_returns_ranked_results_with_page_numbers():
    session = _sqlite_session()
    provider = LocalHashEmbeddingProvider()
    chunks = [
        (1, "Project setup uses Docker Compose and PostgreSQL."),
        (2, "Forbidden functions include system and exec calls."),
    ]
    doc = save_document(
        session,
        filename="spec.pdf",
        storage_path="uploads/spec.pdf",
        page_chunks=chunks,
        embeddings=provider.embed_texts([text for _, text in chunks]),
        user_id="test-user",
    )
    session.commit()

    def override_db():
        yield session

    def override_user():
        return User(id="test-user", email="test@example.com", password_hash="x")

    app.dependency_overrides[require_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    try:
        client = TestClient(app)
        response = client.post(
            "/search",
            json={
                "query": "Which forbidden functions are disallowed?",
                "top_k": 2,
                "document_id": doc.id,
                "mode": "vector",
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["mode"] == "vector"
        assert len(body["results"]) == 2
        assert body["results"][0]["page_number"] == 2
        assert body["results"][0]["filename"] == "spec.pdf"
        assert "Forbidden functions" in body["results"][0]["content"]
    finally:
        app.dependency_overrides.clear()


def test_search_endpoint_returns_503_without_database_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    client = TestClient(app)
    response = client.post("/search", json={"query": "hello"})
    assert response.status_code == 503
