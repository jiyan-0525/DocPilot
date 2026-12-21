"""Question-answering service with page-numbered citations and refusal handling."""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import httpx
from sqlalchemy.orm import Session

from docpilot.services.embedding_service import EmbeddingProvider
from docpilot.services.retrieval_service import (
    RetrievalMode,
    RetrievedChunk,
    retrieve_chunks,
)

REFUSAL_MESSAGE = "Not found in the uploaded documents."
DEFAULT_MIN_SCORE = 0.05

_DEFAULT_BASE_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "scaleway": "https://api.scaleway.ai/v1",
    "openai": "https://api.openai.com/v1",
}

_DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",
    "scaleway": "llama-3.3-70b-instruct",
    "openai": "gpt-4o-mini",
}

_KEY_ENV_BY_PROVIDER = {
    "gemini": "GEMINI_API_KEY",
    "scaleway": "SCW_SECRET_KEY",
    "openai": "OPENAI_API_KEY",
}

_SYSTEM_PROMPT = (
    "You are DocPilot, a strict document question-answering assistant. "
    "Answer the user's question using ONLY the provided document excerpts. "
    "Cite every claim inline using the exact tag shown on each excerpt, "
    "such as [p. 1, Mandatory features] or [p. 2]. "
    "If the excerpts do not contain enough evidence to answer the question, "
    f"reply with exactly: {REFUSAL_MESSAGE}"
)


@dataclass(frozen=True)
class Citation:
    document_id: str
    filename: str
    page_number: int
    section: str
    label: str


@dataclass(frozen=True)
class AnswerResult:
    question: str
    answer: str
    citations: list[Citation]
    sources: list[RetrievedChunk]
    grounded: bool
    mode: RetrievalMode


class LLMProvider(Protocol):
    def generate(self, *, system_prompt: str, user_prompt: str) -> str: ...


def format_citation_label(page_number: int, section: str) -> str:
    cleaned = section.strip()
    if cleaned:
        return f"[p. {page_number}, {cleaned}]"
    return f"[p. {page_number}]"


def build_citations(chunks: Sequence[RetrievedChunk]) -> list[Citation]:
    """Deduplicate (document_id, page_number, section) while preserving rank order."""
    seen: set[tuple[str, int, str]] = set()
    citations: list[Citation] = []
    for chunk in chunks:
        section = chunk.section.strip()
        key = (chunk.document_id, chunk.page_number, section)
        if key in seen:
            continue
        seen.add(key)
        citations.append(
            Citation(
                document_id=chunk.document_id,
                filename=chunk.filename,
                page_number=chunk.page_number,
                section=section,
                label=format_citation_label(chunk.page_number, section),
            )
        )
    return citations


def build_user_prompt(question: str, chunks: Sequence[RetrievedChunk]) -> str:
    excerpts: list[str] = []
    for idx, chunk in enumerate(chunks, start=1):
        label = format_citation_label(chunk.page_number, chunk.section)
        excerpts.append(f"Excerpt {idx} {label} ({chunk.filename}):\n{chunk.content}")
    context = "\n\n".join(excerpts)
    return f"Document excerpts:\n{context}\n\nQuestion: {question}"


class LocalExtractiveLLMProvider:
    """Offline fallback provider for local development and deterministic tests."""

    def generate(self, *, system_prompt: str, user_prompt: str) -> str:
        _ = system_prompt
        marker = "Document excerpts:\n"
        end_marker = "\n\nQuestion:"
        start = user_prompt.find(marker)
        end = user_prompt.find(end_marker)
        if start == -1 or end == -1:
            return REFUSAL_MESSAGE

        body = user_prompt[start + len(marker) : end].strip()
        if not body:
            return REFUSAL_MESSAGE

        first_excerpt = body.split("\n\n", maxsplit=1)[0]
        lines = first_excerpt.splitlines()
        header = lines[0] if lines else ""
        snippet = " ".join(lines[1:]).strip()
        tag_start = header.find("[")
        tag_end = header.find("]")
        tag = header[tag_start : tag_end + 1] if tag_start != -1 and tag_end != -1 else ""
        if len(snippet) > 300:
            snippet = snippet[:297].rstrip() + "..."
        return f"{snippet} {tag}".strip()


class OpenAICompatibleLLMProvider:
    """Client for OpenAI-compatible ``/chat/completions`` endpoints.

    Works with Gemini, Scaleway Generative APIs, OpenAI, and local servers.
    """

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        temperature: float = 0.0,
        timeout: float = 60.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.temperature = temperature
        self.timeout = timeout
        self._client = client

    def _call(self, client: httpx.Client, system_prompt: str, user_prompt: str) -> str:
        payload = {
            "model": self.model,
            "temperature": self.temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        response = client.post(
            f"{self.base_url}/chat/completions",
            json=payload,
            headers=headers,
        )
        response.raise_for_status()
        body = response.json()
        choices = body.get("choices") or []
        if not choices:
            raise ValueError(f"LLM response from {self.model!r} contained no choices")
        content = choices[0].get("message", {}).get("content", "")
        return str(content).strip()

    def generate(self, *, system_prompt: str, user_prompt: str) -> str:
        if self._client is not None:
            return self._call(self._client, system_prompt, user_prompt)
        with httpx.Client(timeout=self.timeout) as client:
            return self._call(client, system_prompt, user_prompt)


def get_llm_provider() -> LLMProvider:
    """Resolve the active LLM provider from environment variables.

    Environment variables:
    - ``LLM_PROVIDER``: ``"gemini"``, ``"scaleway"``, ``"openai"``, or ``"local"``.
      When unset, auto-detects from ``GEMINI_API_KEY`` -> ``SCW_SECRET_KEY`` ->
      ``OPENAI_API_KEY``, otherwise falls back to ``LocalExtractiveLLMProvider``.
    - ``LLM_API_KEY`` (overrides provider-specific key env var)
    - ``LLM_BASE_URL``
    - ``LLM_MODEL``
    """
    provider_name = os.getenv("LLM_PROVIDER", "").strip().lower()

    if provider_name == "local":
        return LocalExtractiveLLMProvider()

    if provider_name in _DEFAULT_BASE_URLS:
        fallback_env = _KEY_ENV_BY_PROVIDER[provider_name]
        api_key = os.getenv("LLM_API_KEY") or os.getenv(fallback_env, "")
        if not api_key:
            raise ValueError(
                f"LLM_PROVIDER={provider_name!r} requires LLM_API_KEY or {fallback_env}"
            )
        base_url = os.getenv("LLM_BASE_URL", _DEFAULT_BASE_URLS[provider_name])
        model = os.getenv("LLM_MODEL", _DEFAULT_MODELS[provider_name])
        return OpenAICompatibleLLMProvider(
            api_key=api_key,
            base_url=base_url,
            model=model,
        )

    if provider_name:
        raise ValueError(f"Unsupported LLM_PROVIDER: {provider_name!r}")

    # Auto-detect when LLM_PROVIDER is unset.
    for name in ("gemini", "scaleway", "openai"):
        api_key = os.getenv(_KEY_ENV_BY_PROVIDER[name], "")
        if api_key:
            base_url = os.getenv("LLM_BASE_URL", _DEFAULT_BASE_URLS[name])
            model = os.getenv("LLM_MODEL", _DEFAULT_MODELS[name])
            return OpenAICompatibleLLMProvider(
                api_key=api_key,
                base_url=base_url,
                model=model,
            )

    return LocalExtractiveLLMProvider()


def answer_question(
    session: Session,
    question: str,
    *,
    top_k: int = 5,
    document_id: str | None = None,
    user_id: str | None = None,
    mode: RetrievalMode = "vector",
    min_score: float = DEFAULT_MIN_SCORE,
    embedding_provider: EmbeddingProvider | None = None,
    llm_provider: LLMProvider | None = None,
) -> AnswerResult:
    """Retrieve evidence, verify grounding, and generate a cited answer."""
    cleaned = question.strip()
    if not cleaned:
        return AnswerResult(
            question=question,
            answer=REFUSAL_MESSAGE,
            citations=[],
            sources=[],
            grounded=False,
            mode=mode,
        )

    chunks = retrieve_chunks(
        session,
        cleaned,
        top_k=top_k,
        document_id=document_id,
        user_id=user_id,
        mode=mode,
        embedding_provider=embedding_provider,
    )
    relevant = [chunk for chunk in chunks if chunk.score >= min_score]
    if not relevant:
        return AnswerResult(
            question=cleaned,
            answer=REFUSAL_MESSAGE,
            citations=[],
            sources=[],
            grounded=False,
            mode=mode,
        )

    provider = llm_provider if llm_provider is not None else get_llm_provider()
    user_prompt = build_user_prompt(cleaned, relevant)
    answer = provider.generate(
        system_prompt=_SYSTEM_PROMPT,
        user_prompt=user_prompt,
    )

    if not answer or answer.strip() == REFUSAL_MESSAGE:
        return AnswerResult(
            question=cleaned,
            answer=REFUSAL_MESSAGE,
            citations=[],
            sources=relevant,
            grounded=False,
            mode=mode,
        )

    return AnswerResult(
        question=cleaned,
        answer=answer,
        citations=build_citations(relevant),
        sources=relevant,
        grounded=True,
        mode=mode,
    )
