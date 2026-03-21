from __future__ import annotations
from typing import Any, Dict, List

from .ranking import rank_context_items


def select_context_items(items: List[Dict[str, Any]], control_state: Dict[str, Any], query_text: str = '') -> List[Dict[str, Any]]:
    ranked = rank_context_items(items, control_state, query_text=query_text)
    phase = control_state.get('current_phase', 'understand')
    track = control_state.get('track', 'fast')
    chosen: List[Dict[str, Any]] = []
    for item in ranked:
        if item.get('relevance_score', 0) < 0:
            continue
        phases = item.get('phases') or []
        if phases and phase not in phases:
            continue
        if track == 'fast' and item.get('priority', 0) < 2 and item.get('relevance_score', 0) < 4:
            continue
        chosen.append(item)
    return chosen
