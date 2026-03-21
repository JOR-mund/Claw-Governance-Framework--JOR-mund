from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Protocol, Sequence

from .models import MemoryRecord


class EmbeddingProvider(Protocol):
    def embed(self, text: str) -> Sequence[float]: ...


class VectorSimilarityScorer(Protocol):
    def similarity(self, left: Sequence[float], right: Sequence[float]) -> float: ...


@dataclass
class SemanticMemoryHit:
    memory_id: str
    score: float
    record: MemoryRecord


class PlaceholderEmbeddingProvider:
    """Host-agnostic placeholder provider.

    This intentionally does not produce embeddings. Real adapters can implement
    the EmbeddingProvider protocol with a local or remote embedding backend.
    """

    def embed(self, text: str) -> Sequence[float]:
        raise NotImplementedError('connect a real embedding backend through the adapter layer')


class PlaceholderVectorSimilarityScorer:
    def similarity(self, left: Sequence[float], right: Sequence[float]) -> float:
        raise NotImplementedError('connect a real vector similarity backend through the adapter layer')


def semantic_rank_memory(query_text: str, records: Iterable[MemoryRecord], embedding_provider: EmbeddingProvider, scorer: VectorSimilarityScorer, *, max_results: int = 5) -> list[SemanticMemoryHit]:
    query_vector = embedding_provider.embed(query_text)
    hits: list[SemanticMemoryHit] = []
    for record in records:
        score = scorer.similarity(query_vector, embedding_provider.embed(record.content))
        hits.append(SemanticMemoryHit(memory_id=record.memory_id, score=score, record=record))
    hits.sort(key=lambda hit: hit.score, reverse=True)
    return hits[:max_results]
