from __future__ import annotations

from dataclasses import asdict
from typing import Dict, List, Tuple

from .models import MemoryRecord


FACT_TYPES = {'user', 'project', 'task'}


def _norm(text: str) -> str:
    return ' '.join(text.lower().split())


def detect_memory_conflicts(records: List[MemoryRecord]) -> List[Dict[str, object]]:
    conflicts: List[Dict[str, object]] = []
    by_tags: Dict[Tuple[str, ...], List[MemoryRecord]] = {}
    for record in records:
        key = tuple(sorted(record.tags))
        by_tags.setdefault(key, []).append(record)

    for tags, group in by_tags.items():
        if len(group) < 2:
            continue
        normalized_contents = {_norm(item.content) for item in group}
        if len(normalized_contents) > 1:
            conflicts.append(
                {
                    'kind': 'content_conflict',
                    'records': [item.memory_id for item in group],
                    'tags': list(tags),
                }
            )
        fact_like = [item for item in group if item.memory_type in FACT_TYPES]
        inference_like = [item for item in group if item.memory_type == 'inference']
        if fact_like and inference_like:
            conflicts.append(
                {
                    'kind': 'fact_vs_inference',
                    'records': [item.memory_id for item in fact_like + inference_like],
                    'tags': list(tags),
                }
            )
    return conflicts


def reconcile_memory_records(records: List[MemoryRecord]) -> Dict[str, object]:
    conflicts = detect_memory_conflicts(records)
    keep: List[MemoryRecord] = []
    suppress: List[MemoryRecord] = []

    suppress_ids = set()
    for conflict in conflicts:
        involved = [r for r in records if r.memory_id in conflict['records']]
        if conflict['kind'] == 'fact_vs_inference':
            for record in involved:
                if record.memory_type == 'inference':
                    suppress_ids.add(record.memory_id)
        elif conflict['kind'] == 'content_conflict':
            facts = [r for r in involved if r.memory_type in FACT_TYPES]
            if facts:
                winner = sorted(facts, key=lambda r: (r.confidence == 'high', r.updated_at or '', r.created_at or ''), reverse=True)[0]
                for record in involved:
                    if record.memory_id != winner.memory_id and record.memory_type in FACT_TYPES:
                        suppress_ids.add(record.memory_id)

    for record in records:
        if record.memory_id in suppress_ids:
            suppress.append(record)
        else:
            keep.append(record)

    return {
        'conflicts': conflicts,
        'keep': [asdict(item) for item in keep],
        'suppress': [asdict(item) for item in suppress],
    }
