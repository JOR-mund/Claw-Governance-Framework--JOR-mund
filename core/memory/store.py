from __future__ import annotations
from datetime import datetime, timezone
from typing import Iterable, List
from .models import MemoryRecord, MemoryQuery
from .ttl import apply_default_ttl, is_memory_expired


class InMemoryMemoryStore:
    def __init__(self) -> None:
        self._records: List[MemoryRecord] = []

    def add(self, record: MemoryRecord) -> None:
        prepared = apply_default_ttl(record)
        self._records.append(prepared)

    def list_all(self, namespace: str | None = None) -> List[MemoryRecord]:
        """Return all non-expired records, optionally filtered by *namespace*."""
        now_iso = datetime.now(timezone.utc).isoformat()
        if namespace is None:
            return [r for r in self._records if not is_memory_expired(r, now_iso=now_iso)]
        return [
            r for r in self._records
            if r.namespace == namespace and not is_memory_expired(r, now_iso=now_iso)
        ]

    def search(self, query: MemoryQuery) -> List[MemoryRecord]:
        terms = [term.lower() for term in query.query.split() if term.strip()]
        filtered: List[tuple[int, MemoryRecord]] = []
        now_iso = datetime.now(timezone.utc).isoformat()
        for record in self._records:
            if is_memory_expired(record, now_iso=now_iso):
                continue
            if query.memory_types and record.memory_type not in query.memory_types:
                continue
            if query.required_tags and not all(tag in record.tags for tag in query.required_tags):
                continue
            haystack = ' '.join([record.content, ' '.join(record.tags), ' '.join(record.source_refs)]).lower()
            score = sum(1 for term in terms if term in haystack)
            if terms and score == 0:
                continue
            # Use a shallow copy to avoid mutating the stored record in-place
            import dataclasses as _dc
            updated = _dc.replace(record, last_accessed_at=now_iso)
            filtered.append((score, updated))
        filtered.sort(key=lambda item: (item[0], len(item[1].source_refs)), reverse=True)
        return [record for _, record in filtered[: query.max_results]]

    def bulk_add(self, records: Iterable[MemoryRecord]) -> None:
        for record in records:
            self.add(record)
