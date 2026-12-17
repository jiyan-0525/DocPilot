import json
import math

import httpx
import pytest

from docpilot.services.embedding_service import (
    EMBEDDING_DIMENSIONS,
    LocalHashEmbeddingProvider,
    OpenAICompatibleEmbeddingProvider,
    get_embedding_provider,
)


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def test_local_hash_provider_dimensions_normalization_and_similarity():
    provider = LocalHashEmbeddingProvider()
    vectors = provider.embed_texts(
        [
            "Mandatory features include user login and file upload.",
            "Evaluation focuses on error handling and memory leaks.",
        ]
    )
    assert len(vectors) == 2
    assert all(len(v) == EMBEDDING_DIMENSIONS for v in vectors)
    for vec in vectors:
        norm = math.sqrt(sum(x * x for x in vec))
        assert math.isclose(norm, 1.0, rel_tol=1e-6)

    query_vec = provider.embed_query("What are the mandatory features for login?")
    assert _cosine(query_vec, vectors[0]) > _cosine(query_vec, vectors[1])
    assert provider.embed_texts([]) == []


def test_openai_compatible_provider_sorts_by_index_and_validates_dimensions():
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        payload = json.loads(request.content.decode("utf-8"))
        assert payload["model"] == "qwen3-embedding-8b"
        assert payload["input"] == ["first", "second"]
        assert request.headers["authorization"] == "Bearer secret-key"
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": [0.0, 1.0, 0.0, 0.0]},
                    {"index": 0, "embedding": [1.0, 0.0, 0.0, 0.0]},
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleEmbeddingProvider(
        api_key="secret-key",
        base_url="https://api.scaleway.ai/v1",
        model="qwen3-embedding-8b",
        dimensions=4,
        client=client,
    )

    vectors = provider.embed_texts(["first", "second"])
    assert len(captured_requests) == 1
    assert str(captured_requests[0].url) == "https://api.scaleway.ai/v1/embeddings"
    assert vectors == [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
    ]


def test_openai_compatible_provider_rejects_wrong_dimension():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"data": [{"index": 0, "embedding": [0.1, 0.2]}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleEmbeddingProvider(
        api_key="secret-key",
        base_url="https://api.scaleway.ai/v1",
        model="qwen3-embedding-8b",
        dimensions=4,
        client=client,
    )

    with pytest.raises(ValueError, match="Expected embedding of dimension 4, got 2"):
        provider.embed_query("hello")


def test_get_embedding_provider_env_selection(monkeypatch):
    monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
    monkeypatch.delenv("EMBEDDING_API_KEY", raising=False)
    assert isinstance(get_embedding_provider(), LocalHashEmbeddingProvider)

    monkeypatch.setenv("EMBEDDING_PROVIDER", "none")
    assert get_embedding_provider() is None

    monkeypatch.setenv("EMBEDDING_PROVIDER", "scaleway")
    monkeypatch.setenv("SCW_SECRET_KEY", "scw-test-key")
    provider = get_embedding_provider()
    assert isinstance(provider, OpenAICompatibleEmbeddingProvider)
    assert provider.base_url == "https://api.scaleway.ai/v1"
    assert provider.api_key == "scw-test-key"
