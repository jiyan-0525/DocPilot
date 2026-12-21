from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from docpilot.db import (
    Base,
    Document,
    DocumentChunk,
    create_user,
    delete_document,
    get_user_by_email,
    list_documents,
    save_document,
)


def test_list_documents_return_newest_first_with_chunk_counts():
    session = _sqlite_session()

    save_document(
        session,
        filename="a.pdf",
        storage_path="uploads/a.pdf",
        page_chunks=[],
    )
    save_document(
        session,
        filename="b.pdf",
        storage_path="uploads/b.pdf",
        page_chunks=[(1, "b1")],
    )
    session.commit()

    rows = list_documents(session)
    assert [(doc.filename, count) for doc, count in rows] == [
        ("b.pdf", 1),
        ("a.pdf", 0),
    ]


def test_delete_document_removes_document_and_chunks():
    session = _sqlite_session()

    doc = save_document(
        session,
        filename="temp.pdf",
        storage_path="uploads/temp.pdf",
        page_chunks=[(1, "chunk one"), (2, "chunk two")],
    )
    session.commit()

    assert delete_document(session, "missing-id") is None

    deleted = delete_document(session, doc.id)
    assert deleted is not None
    assert deleted.id == doc.id
    session.commit()

    assert session.get(Document, doc.id) is None
    assert session.query(DocumentChunk).filter_by(document_id=doc.id).all() == []

def _sqlite_session() -> Session:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_models_mirror_migration_tables():
    assert set(Base.metadata.tables) == {"users", "documents", "document_chunks"}
    assert "user_id" in Base.metadata.tables["documents"].columns
    assert "embedding" in Base.metadata.tables["document_chunks"].columns


def test_create_and_get_user_by_email():
    session = _sqlite_session()

    user = create_user(
        session,
        email=" Alice@Example.com ",
        password_hash="hashed-secret",
    )
    session.commit()

    found = get_user_by_email(session, "alice@example.com")
    assert found is not None
    assert found.id == user.id
    assert found.email == "alice@example.com"
    assert found.password_hash == "hashed-secret"
    assert get_user_by_email(session, "missing@example.com") is None


def test_save_document_persists_document_and_page_chunks():
    session = _sqlite_session()

    document = save_document(
        session,
        filename="sample.pdf",
        storage_path="uploads/sample.pdf",
        page_chunks=[(1, "first chunk"), (1, "second chunk"), (2, "third chunk")],
    )
    session.commit()

    stored = session.get(Document, document.id)
    assert stored is not None
    assert stored.filename == "sample.pdf"
    assert stored.storage_path == "uploads/sample.pdf"
    assert stored.status == "extracted"

    chunks = session.query(DocumentChunk).order_by(DocumentChunk.chunk_index).all()
    assert [(c.chunk_index, c.page_number, c.content) for c in chunks] == [
        (0, 1, "first chunk"),
        (1, 1, "second chunk"),
        (2, 2, "third chunk"),
    ]
    # Embeddings are not computed yet (Phase 4+).
    assert all(c.embedding is None for c in chunks)
