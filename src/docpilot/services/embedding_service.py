"""Embedding providers for DocPilot.

Supports OpenAI-compatible HTTP APIs (Scaleway Generative APIs, OpenAI, Ollama,
etc.) as well as a deterministic local feature-hashing provider for offline
development and tests.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
from collections.abc import Sequence
from typing import Protocol

import httpx

EMBEDDING_DIMENSIONS = 1536

_TOKEN_RE = re.compile(r"[a-z0-9]+")

_DEFAULT_BASE_URLS = {
    "scaleway": "https://api.scaleway.ai/v1",
    "openai": "https://api.openai.com/v1",
}

_DEFAULT_MODELS = {
    "scaleway": "qwen3-embedding-8b",
    "openai": "text-embedding-3-small",
}


class EmbeddingProvider(Protocol):
    dimensions: int

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


def _tokenize(text: str) -> list[str]:
    words = _TOKEN_RE.findall(text.lower())
    bigrams = [f"{words[i]}_{words[i + 1]}" for i in range(len(words) - 1)]
    return words + bigrams


class LocalHashEmbeddingProvider:
    """Deterministic bag-of-ngrams feature-hashing embedder.

    Produces L2-normalized vectors of length ``dimensions`` without external
    dependencies or API calls. Intended for local development and testing.
    """

    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS) -> None:
        if dimensions <= 0:
            raise ValueError("dimensions must be positive")
        self.dimensions = dimensions

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dimensions
        for token in _tokenize(text):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            value = int.from_bytes(digest, "little")
            idx = value % self.dimensions
            sign = 1.0 if (value >> 63) == 0 else -1.0
            vec[idx] += sign

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0.0:
            vec = [v / norm for v in vec]
        return vec

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed_one(text)


class OpenAICompatibleEmbeddingProvider:
    """Client for OpenAI-compatible ``/embeddings`` endpoints.

    Works with Scaleway Generative APIs, OpenAI, and local OpenAI-compatible
    servers (e.g. Ollama, vLLM).
    """

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        dimensions: int = EMBEDDING_DIMENSIONS,
        send_dimensions: bool = False,
        batch_size: int = 64,
        timeout: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.dimensions = dimensions
        self.send_dimensions = send_dimensions
        self.batch_size = batch_size
        self.timeout = timeout
        self._client = client

    def _request_batch(self, client: httpx.Client, batch: list[str]) -> list[list[float]]:
        payload: dict[str, object] = {
            "model": self.model,
            "input": batch,
        }
        if self.send_dimensions:
            payload["dimensions"] = self.dimensions

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        response = client.post(
            f"{self.base_url}/embeddings",
            json=payload,
            headers=headers,
        )
        response.raise_for_status()
        body = response.json()
        data = sorted(body["data"], key=lambda item: item["index"])

        if len(data) != len(batch):
            raise ValueError(
                f"Expected {len(batch)} embeddings, received {len(data)}"
            )

        vectors: list[list[float]] = []
        for item in data:
            vec = [float(x) for x in item["embedding"]]
            if len(vec) != self.dimensions:
                raise ValueError(
                    f"Expected embedding of dimension {self.dimensions}, "
                    f"got {len(vec)} from model {self.model!r}"
                )
            vectors.append(vec)
        return vectors

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        items = list(texts)
        if not items:
            return []

        results: list[list[float]] = []
        if self._client is not None:
            for start in range(0, len(items), self.batch_size):
                results.extend(
                    self._request_batch(
                        self._client, items[start : start + self.batch_size]
                    )
                )
            return results

        with httpx.Client(timeout=self.timeout) as client:
            for start in range(0, len(items), self.batch_size):
                results.extend(
                    self._request_batch(client, items[start : start + self.batch_size])
                )
        return results

    def embed_query(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]


def get_embedding_provider() -> EmbeddingProvider | None:
    """Resolve the active embedding provider from environment variables.

    Environment variables:
    - ``EMBEDDING_PROVIDER``: ``"local"``, ``"scaleway"``, ``"openai"``, or
      ``"none"``/``"off"``. When unset, uses an OpenAI-compatible provider if
      ``EMBEDDING_API_KEY`` is set, otherwise falls back to ``LocalHashEmbeddingProvider``.
    - ``EMBEDDING_API_KEY`` (or ``SCW_SECRET_KEY`` / ``OPENAI_API_KEY``)
    - ``EMBEDDING_BASE_URL``
    - ``EMBEDDING_MODEL``
    - ``EMBEDDING_SEND_DIMENSIONS``: ``"true"``/``"1"`` to pass ``dimensions``
      in the API payload (useful for OpenAI/Matryoshka models).
    """
    provider_name = os.getenv("EMBEDDING_PROVIDER", "").strip().lower()

    if provider_name in {"none", "off", "disabled"}:
        return None

    if provider_name == "local":
        return LocalHashEmbeddingProvider(dimensions=EMBEDDING_DIMENSIONS)

    if provider_name in {"scaleway", "openai"}:
        fallback_key_env = (
            "SCW_SECRET_KEY" if provider_name == "scaleway" else "OPENAI_API_KEY"
        )
        api_key = os.getenv("EMBEDDING_API_KEY") or os.getenv(fallback_key_env, "")
        if not api_key:
            raise ValueError(
                f"EMBEDDING_PROVIDER={provider_name!r} requires "
                f"EMBEDDING_API_KEY or {fallback_key_env}"
            )
        base_url = os.getenv("EMBEDDING_BASE_URL", _DEFAULT_BASE_URLS[provider_name])
        model = os.getenv("EMBEDDING_MODEL", _DEFAULT_MODELS[provider_name])
        send_dims = os.getenv("EMBEDDING_SEND_DIMENSIONS", "").lower() in {
            "1",
            "true",
            "yes",
        }
        return OpenAICompatibleEmbeddingProvider(
            api_key=api_key,
            base_url=base_url,
            model=model,
            dimensions=EMBEDDING_DIMENSIONS,
            send_dimensions=send_dims,
        )

    if provider_name:
        raise ValueError(f"Unsupported EMBEDDING_PROVIDER: {provider_name!r}")

    # Auto-detect when EMBEDDING_PROVIDER is unset.
    api_key = os.getenv("EMBEDDING_API_KEY", "")
    if api_key:
        base_url = os.getenv("EMBEDDING_BASE_URL", _DEFAULT_BASE_URLS["scaleway"])
        model = os.getenv("EMBEDDING_MODEL", _DEFAULT_MODELS["scaleway"])
        send_dims = os.getenv("EMBEDDING_SEND_DIMENSIONS", "").lower() in {
            "1",
            "true",
            "yes",
        }
        return OpenAICompatibleEmbeddingProvider(
            api_key=api_key,
            base_url=base_url,
            model=model,
            dimensions=EMBEDDING_DIMENSIONS,
            send_dimensions=send_dims,
        )

    return LocalHashEmbeddingProvider(dimensions=EMBEDDING_DIMENSIONS)
