from __future__ import annotations
from typing import Any, Dict, List, Tuple


def _estimate_tokens(text: str) -> int:
    return max(1, len(text.split()))


def prune_context_items(items: List[Dict[str, Any]], max_tokens: int) -> Tuple[List[Dict[str, Any]], int]:
    kept: List[Dict[str, Any]] = []
    used = 0
    for item in items:
        estimated = item.get('estimated_tokens') or _estimate_tokens(item.get('content', ''))
        if used + estimated > max_tokens:
            continue
        new_item = dict(item)
        new_item['estimated_tokens'] = estimated
        kept.append(new_item)
        used += estimated
    return kept, used
