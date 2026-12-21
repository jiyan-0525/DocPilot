import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from docpilot.db import Base, User, save_document
from docpilot.main import app, get_current_user, require_db
from docpilot.services.embedding_service import LocalHashEmbeddingProvider
from docpilot.services.qa_service import (
    REFUSAL_MESSAGE,
    LocalExtractiveLLMProvider,
    OpenAICompatibleLLMProvider,
    answer_question,
)


def _sqlite_session() -> Session:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return Session(engine)


class _StubLLM:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.called = False

    def generate(self, *, system_prompt: str, user_prompt: str) -> str:
        _ = (system_prompt, user_prompt)
        self.called = True
        return self.reply


def test_answer_question_returns_grounded_answer_and_deduplicates_citations():
    session = _sqlite_session()
    embedder = LocalHashEmbeddingProvider()
    chunks = [
        (1, "Mandatory features require user authentication and PDF upload."),
        (1, "Mandatory features also require input validation for PDF files."),
        (2, "Evaluation criteria focus on error handling and unit test coverage."),
    ]
    save_document(
        session,
        filename="subject.pdf",
        storage_path="uploads/subject.pdf",
        page_chunks=chunks,
        embeddings=embedder.embed_texts([text for _, text in chunks]),
    )
    session.commit()

    stub_llm = _StubLLM("The project requires user authentication and PDF upload [p. 1].")
    result = answer_question(
        session,
        "What are the mandatory features for PDF upload?",
        top_k=3,
        mode="vector",
        embedding_provider=embedder,
        llm_provider=stub_llm,
    )

    assert stub_llm.called is True
    assert result.grounded is True
    assert "[p. 1]" in result.answer
    assert len(result.sources) >= 1
    # Page 1 appears in two chunks, but citations should deduplicate (doc, page, section).
    page_ones = [c for c in result.citations if c.page_number == 1]
    assert len(page_ones) == 1
    assert page_ones[0].label == "[p. 1]"


def test_answer_question_refuses_when_no_evidence_without_calling_llm():
    session = _sqlite_session()
    embedder = LocalHashEmbeddingProvider()
    stub_llm = _StubLLM("Should never be called")

    result = answer_question(
        session,
        "What is the capital of Mars?",
        mode="vector",
        embedding_provider=embedder,
        llm_provider=stub_llm,
    )

    assert stub_llm.called is False
    assert result.grounded is False
    assert result.answer == REFUSAL_MESSAGE
    assert result.citations == []
    assert result.sources == []


def test_openai_compatible_llm_provider_parses_chat_completion():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL("https://example.test/v1/chat/completions")
        assert request.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"role": "assistant", "content": "Grounded answer [p. 2]."}}
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as http_client:
        provider = OpenAICompatibleLLMProvider(
            api_key="test-key",
            base_url="https://example.test/v1",
            model="test-model",
            client=http_client,
        )
        reply = provider.generate(system_prompt="sys", user_prompt="user")

    assert reply == "Grounded answer [p. 2]."


def test_ask_endpoint_returns_answer_and_503_without_db(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "local")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local")

    client = TestClient(app)
    no_db_resp = client.post("/ask", json={"question": "anything"})
    assert no_db_resp.status_code == 503

    session = _sqlite_session()
    embedder = LocalHashEmbeddingProvider()
    chunks = [(2, "Evaluation criteria focus on error handling and citations.")]
    save_document(
        session,
        filename="eval.pdf",
        storage_path="uploads/eval.pdf",
        page_chunks=chunks,
        embeddings=embedder.embed_texts([text for _, text in chunks]),
        user_id="test-user",
    )
    session.commit()

    def _override_db():
        yield session

    def _override_user():
        return User(id="test-user", email="test@example.com", password_hash="x")

    app.dependency_overrides[require_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user
    try:
        resp = client.post(
            "/ask",
            json={"question": "What do evaluation criteria focus on?", "mode": "vector"},
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    body = resp.json()
    assert body["grounded"] is True
    assert "[p. 2]" in body["answer"]
    assert body["citations"][0]["page_number"] == 2
    assert isinstance(LocalExtractiveLLMProvider(), LocalExtractiveLLMProvider)
