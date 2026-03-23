from __future__ import annotations
from typing import Any, Dict, List, Optional, Protocol
from .models import MemoryQuery


class SearchableMemoryStore(Protocol):
    def search(self, query: MemoryQuery): ...


DEFAULT_ALLOWED_SENSITIVITY = {'normal', 'internal'}


def retrieve_memory(
    store: SearchableMemoryStore,
    query_text: str,
    *,
    memory_types: List[str] | None = None,
    required_tags: List[str] | None = None,
    max_results: int = 5,
    allowed_sensitivity: set[str] | None = None,
    namespace: Optional[str] = None,
) -> Dict[str, Any]:
    allowed = allowed_sensitivity or DEFAULT_ALLOWED_SENSITIVITY
    query = MemoryQuery(
        query=query_text,
        memory_types=memory_types or [],
        required_tags=required_tags or [],
        max_results=max_results,
        namespace=namespace,
    )
    results = [record for record in store.search(query) if record.sensitivity in allowed]
    return {
        'query': query_text,
        'count': len(results),
        'results': [
            {
                'memory_id': record.memory_id,
                'memory_type': record.memory_type,
                'content': record.content,
                'tags': record.tags,
                'source_refs': record.source_refs,
                'confidence': record.confidence,
                'sensitivity': record.sensitivity,
            }
            for record in results
        ],
    }
