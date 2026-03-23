from __future__ import annotations

from dataclasses import asdict
from typing import Dict, List, Tuple

from .models import MemoryRecord


FACT_TYPES = {'user', 'project', 'task'}

# Ordered weight map so that medium confidence correctly outranks low
# (previously only 'high' was distinguished, causing low+newer to beat medium+older)
_CONFIDENCE_RANK: Dict[str, int] = {'high': 2, 'medium': 1, 'low': 0}


def _norm(text: str) -> str:
    return ' '.join(text.lower().split())


def _confidence_rank(record: MemoryRecord) -> int:
    return _CONFIDENCE_RANK.get(record.confidence, 0)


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

    # ── Cross-tag semantic overlap detection ──────────────────────────────
    # Records with *different* tag sets but highly overlapping content tokens
    # represent the most common real-world conflict scenario that pure
    # tag-equality matching silently misses (e.g. two notes about the same
    # topic written with slightly different labels).

    def _token_set(text: str) -> frozenset:
        """Return meaningful tokens (length > 2) from *text* as a frozenset."""
        return frozenset(w for w in text.lower().split() if len(w) > 2)

    def _jaccard(a: frozenset, b: frozenset) -> float:
        if not a and not b:
            return 1.0
        union = a | b
        return len(a & b) / len(union) if union else 0.0

    # Collect all records once; only compare *across* different tag groups to
    # avoid re-flagging pairs already handled by the same-tag loop above.
    all_groups = list(by_tags.values())
    seen_pairs: set = set()
    for i, g1 in enumerate(all_groups):
        for g2 in all_groups[i + 1:]:
            for r1 in g1:
                for r2 in g2:
                    pair_key = tuple(sorted((r1.memory_id, r2.memory_id)))
                    if pair_key in seen_pairs:
                        continue
                    seen_pairs.add(pair_key)
                    if _jaccard(_token_set(r1.content), _token_set(r2.content)) >= 0.6:
                        conflicts.append(
                            {
                                'kind': 'semantic_overlap',
                                'records': [r1.memory_id, r2.memory_id],
                                'tags': [
                                    list(sorted(r1.tags)),
                                    list(sorted(r2.tags)),
                                ],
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
            candidates = facts if facts else involved
            # Sort by confidence rank (high > medium > low), then by recency
            winner = sorted(
                candidates,
                key=lambda r: (_confidence_rank(r), r.updated_at or '', r.created_at or ''),
                reverse=True,
            )[0]
            for record in candidates:
                if record.memory_id != winner.memory_id:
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
