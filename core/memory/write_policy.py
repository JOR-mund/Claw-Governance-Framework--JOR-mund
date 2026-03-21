from __future__ import annotations
from typing import Any, Dict, List


def should_store_memory(candidate: Dict[str, Any]) -> Dict[str, Any]:
    reasons: List[str] = []
    decision = True

    if candidate.get('sensitivity') in {'secret', 'credential'}:
        decision = False
        reasons.append('sensitive memory is not eligible for storage')
    if candidate.get('confidence') == 'low':
        decision = False
        reasons.append('low-confidence memory is not eligible for storage')
    if not candidate.get('source_refs'):
        decision = False
        reasons.append('memory must include source_refs')
    if candidate.get('memory_type') == 'inference' and not candidate.get('approved_for_memory', False):
        decision = False
        reasons.append('inferences require explicit approval before storage')

    return {'store': decision, 'reasons': reasons}
