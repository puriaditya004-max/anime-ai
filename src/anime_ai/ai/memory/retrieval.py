from __future__ import annotations

import json
import math
import re
from typing import Protocol

from anime_ai.ai.memory import store
from anime_ai.core.config import settings


class EmbeddingProvider(Protocol):
    model: str

    def embed(self, text: str, *, task: str) -> list[float]: ...


class MemoryRetriever(Protocol):
    def search(self, project_id: str, query: str, limit: int = 10) -> list[dict]: ...


def _limit(value: int) -> int:
    return max(1, min(50, value))


def _keyword_search(project_id: str, query: str, limit: int = 10) -> list[dict]:
    terms = [term.casefold() for term in re.findall(r"[\w'-]+", query) if len(term) > 1]
    if not terms:
        return []
    results = []
    for item in store.list_project_memory(project_id):
        haystack = " ".join([item["name"], json.dumps(item["content"], ensure_ascii=False)]).casefold()
        score = sum(haystack.count(term) * (3 if term in item["name"].casefold() else 1) for term in terms)
        if score:
            results.append({**item, "relevance_score": score})
    return sorted(results, key=lambda item: (-item["relevance_score"], item["entity_type"], item["name"]))[:_limit(limit)]


def _cosine(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        raise ValueError("Embedding vectors must have the same non-zero dimension.")
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if not left_norm or not right_norm:
        raise ValueError("Embedding vectors must not be zero vectors.")
    return sum(a * b for a, b in zip(left, right)) / (left_norm * right_norm)


class VectorMemoryRetriever:
    """Persistent cosine retrieval with provider and SQLite storage interfaces."""

    def __init__(self, embedder: EmbeddingProvider):
        self.embedder = embedder

    @staticmethod
    def _document_text(item: dict) -> str:
        content = json.dumps(item["content"], ensure_ascii=False, sort_keys=True)
        return f"title: {item['name'] or 'none'} | text: {content}"

    def search(self, project_id: str, query: str, limit: int = 10) -> list[dict]:
        if not query.strip():
            return []
        items = store.list_project_memory(project_id)
        if not items:
            return []
        query_vector = self.embedder.embed(f"task: search result | query: {query.strip()}", task="query")
        results = []
        for item in items:
            entity_id = item.get("entity_id")
            if not entity_id:
                continue
            vector = store.get_memory_vector(entity_id, self.embedder.model)
            if vector is None:
                vector = self.embedder.embed(self._document_text(item), task="document")
                store.save_memory_vector(entity_id, self.embedder.model, vector)
            score = _cosine(query_vector, vector)
            results.append({**item, "relevance_score": round(score, 6), "retrieval_method": "vector"})
        return sorted(
            results,
            key=lambda item: (-item["relevance_score"], item["entity_type"], item["name"]),
        )[:_limit(limit)]


def _configured_retriever() -> MemoryRetriever | None:
    if not settings.memory_vector_enabled or not settings.gemini_api_key:
        return None
    from anime_ai.ai.router.media import GeminiEmbeddingProvider

    return VectorMemoryRetriever(GeminiEmbeddingProvider(
        api_key=settings.gemini_api_key,
        model=settings.gemini_embedding_model,
        timeout=settings.media_timeout_seconds,
    ))


def search_project_memory(
    project_id: str,
    query: str,
    limit: int = 10,
    *,
    retriever: MemoryRetriever | None = None,
) -> list[dict]:
    selected = retriever if retriever is not None else _configured_retriever()
    if selected is not None:
        try:
            return selected.search(project_id, query, limit)
        except Exception:
            # Memory search remains available when the remote vector provider is down.
            return _keyword_search(project_id, query, limit)
    return _keyword_search(project_id, query, limit)
