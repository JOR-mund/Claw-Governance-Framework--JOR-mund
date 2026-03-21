from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Protocol, Sequence


class EmbeddingProvider(Protocol):
    def embed(self, text: str) -> Sequence[float]: ...


class VectorSimilarityScorer(Protocol):
    def similarity(self, left: Sequence[float], right: Sequence[float]) -> float: ...


@dataclass
class SemanticContextHit:
    item: Mapping[str, object]
    score: float


class PlaceholderEmbeddingProvider:
    def embed(self, text: str) -> Sequence[float]:
        raise NotImplementedError('connect a real embedding backend through the adapter layer')


class PlaceholderVectorSimilarityScorer:
    def similarity(self, left: Sequence[float], right: Sequence[float]) -> float:
        raise NotImplementedError('connect a real vector similarity backend through the adapter layer')


def semantic_rank_context_items(query_text: str, items: Iterable[Mapping[str, object]], embedding_provider: EmbeddingProvider, scorer: VectorSimilarityScorer, *, max_results: int = 10) -> list[SemanticContextHit]:
    query_vector = embedding_provider.embed(query_text)
    hits: list[SemanticContextHit] = []
    for item in items:
        content = str(item.get('content', ''))
        score = scorer.similarity(query_vector, embedding_provider.embed(content))
        hits.append(SemanticContextHit(item=item, score=score))
    hits.sort(key=lambda hit: hit.score, reverse=True)
    return hits[:max_results]
