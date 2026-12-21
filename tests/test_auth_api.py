from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from docpilot.db import Base, save_document
from docpilot.main import app, require_db


def _make_test_client() -> TestClient:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_require_db():
        with TestingSession() as session:
            yield session

    app.dependency_overrides[require_db] = override_require_db
    return TestClient(app)


def test_register_login_and_me():
    client = _make_test_client()
    try:
        res = client.post(
            "/auth/register",
            json={"email": "Alice@Example.com", "password": "password123"},
        )
        assert res.status_code == 201
        data = res.json()
        assert data["token_type"] == "bearer"
        assert data["user"]["email"] == "alice@example.com"
        token = data["access_token"]

        me_res = client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert me_res.status_code == 200
        assert me_res.json() == {"id": data["user"]["id"], "email": "alice@example.com"}

        login_res = client.post(
            "/auth/login",
            json={"email": "alice@example.com", "password": "password123"},
        )
        assert login_res.status_code == 200
        assert login_res.json()["user"]["id"] == data["user"]["id"]
    finally:
        app.dependency_overrides.clear()


def test_register_duplicate_and_invalid_login():
    client = _make_test_client()
    try:
        first = client.post(
            "/auth/register",
            json={"email": "bob@example.com", "password": "password123"},
        )
        assert first.status_code == 201

        dup = client.post(
            "/auth/register",
            json={"email": "bob@example.com", "password": "password123"},
        )
        assert dup.status_code == 409

        bad_login = client.post(
            "/auth/login",
            json={"email": "bob@example.com", "password": "wrong-password"},
        )
        assert bad_login.status_code == 401

        no_auth = client.get("/auth/me")
        assert no_auth.status_code == 401

        bad_auth = client.get("/auth/me", headers={"Authorization": "Bearer bad-token"})
        assert bad_auth.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_documents_and_search_isolated_per_user():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_require_db():
        with TestingSession() as session:
            yield session

    app.dependency_overrides[require_db] = override_require_db
    client = TestClient(app)
    try:
        alice = client.post(
            "/auth/register",
            json={"email": "alice@example.com", "password": "password123"},
        ).json()
        bob = client.post(
            "/auth/register",
            json={"email": "bob@example.com", "password": "password123"},
        ).json()

        with TestingSession() as session:
            doc_alice = save_document(
                session,
                filename="alice.pdf",
                storage_path="uploads/alice.pdf",
                page_chunks=[(1, "Alice secret roadmap")],
                user_id=alice["user"]["id"],
            )
            doc_bob = save_document(
                session,
                filename="bob.pdf",
                storage_path="uploads/bob.pdf",
                page_chunks=[(1, "Bob secret roadmap")],
                user_id=bob["user"]["id"],
            )
            session.commit()

        alice_headers = {"Authorization": f"Bearer {alice['access_token']}"}
        bob_headers = {"Authorization": f"Bearer {bob['access_token']}"}

        alice_docs = client.get("/documents", headers=alice_headers).json()
        assert [d["filename"] for d in alice_docs] == ["alice.pdf"]

        bob_search = client.post(
            "/search",
            json={"query": "roadmap", "mode": "keyword"},
            headers=bob_headers,
        ).json()
        assert [hit["filename"] for hit in bob_search["results"]] == ["bob.pdf"]

        # Alice cannot delete Bob's document.
        del_res = client.delete(f"/documents/{doc_bob.id}", headers=alice_headers)
        assert del_res.status_code == 404

        # Alice can delete her own document.
        del_own = client.delete(f"/documents/{doc_alice.id}", headers=alice_headers)
        assert del_own.status_code == 204
    finally:
        app.dependency_overrides.clear()
