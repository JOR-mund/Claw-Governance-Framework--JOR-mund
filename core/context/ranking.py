from __future__ import annotations

from typing import Any, Dict, List


def _tokenize(text: str) -> set[str]:
    return {part.strip().lower() for part in text.replace('/', ' ').replace('_', ' ').split() if part.strip()}


def score_context_item(item: Dict[str, Any], control_state: Dict[str, Any], query_text: str = '') -> float:
    score = float(item.get('priority', 0))

    if item.get('stale'):
        return -1000.0

    phase = control_state.get('current_phase', '')
    phases = item.get('phases') or []
    if phase and phases:
        score += 4.0 if phase in phases else -3.0

    track = control_state.get('track', 'fast')
    if track == 'deep':
        score += 1.0 if item.get('kind') in {'evidence', 'memory', 'constraint'} else 0.0
    else:
        score += 1.0 if item.get('priority', 0) >= 3 else -0.5

    query_terms = _tokenize(query_text)
    goal_terms = _tokenize(str(control_state.get('task_goal', '')))
    constraint_terms = _tokenize(' '.join(str(x) for x in control_state.get('constraints', {}).keys()))
    item_terms = _tokenize(str(item.get('content', ''))) | _tokenize(' '.join(item.get('tags', []))) | _tokenize(str(item.get('kind', '')))

    score += 1.5 * len(query_terms & item_terms)
    score += 1.0 * len(goal_terms & item_terms)
    score += 0.5 * len(constraint_terms & item_terms)

    freshness = item.get('freshness_boost', 0)
    score += float(freshness)
    return score



def rank_context_items(items: List[Dict[str, Any]], control_state: Dict[str, Any], query_text: str = '') -> List[Dict[str, Any]]:
    ranked: List[Dict[str, Any]] = []
    for item in items:
        enriched = dict(item)
        enriched['relevance_score'] = score_context_item(item, control_state, query_text=query_text)
        ranked.append(enriched)
    ranked.sort(key=lambda item: (item.get('relevance_score', 0.0), item.get('updated_at', '')), reverse=True)
    return ranked
