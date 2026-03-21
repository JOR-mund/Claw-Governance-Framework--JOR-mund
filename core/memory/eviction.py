from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable, List, Tuple

from .models import MemoryRecord
from .ttl import is_memory_expired

_CONFIDENCE_WEIGHT = {'low': 0, 'medium': 2, 'high': 4}
_TYPE_WEIGHT = {'user': 6, 'project': 5, 'task': 3, 'episodic': 2, 'inference': 1}


def _parse_iso(value: str | None) -> datetime:
    if not value:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)


def eviction_score(record: MemoryRecord, now_iso: str | None = None) -> float:
    if is_memory_expired(record, now_iso=now_iso):
        return -1e9
    confidence = _CONFIDENCE_WEIGHT.get(record.confidence, 1)
    mem_type = _TYPE_WEIGHT.get(record.memory_type, 1)
    tag_bonus = min(len(record.tags), 4)
    access_dt = _parse_iso(record.last_accessed_at or record.updated_at or record.created_at)
    age_days = max((datetime.now(timezone.utc) - access_dt).days, 0)
    freshness_penalty = min(age_days, 365) / 30.0
    return confidence + mem_type + tag_bonus - freshness_penalty


def pick_eviction_candidates(records: Iterable[MemoryRecord], *, max_records: int, now_iso: str | None = None) -> Tuple[List[MemoryRecord], List[MemoryRecord]]:
    records = list(records)
    expired = [record for record in records if is_memory_expired(record, now_iso=now_iso)]
    survivors = [record for record in records if not is_memory_expired(record, now_iso=now_iso)]
    if len(survivors) <= max_records:
        return survivors, expired
    ranked = sorted(survivors, key=lambda record: (eviction_score(record, now_iso=now_iso), record.updated_at or '', record.created_at or ''))
    evict_count = len(survivors) - max_records
    extra_evictions = ranked[:evict_count]
    keep = ranked[evict_count:]
    return keep, expired + extra_evictions
