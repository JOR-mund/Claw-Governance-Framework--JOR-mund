from __future__ import annotations
from typing import Any, Dict


def allocate_context_budget(control_state: Dict[str, Any], total_budget_tokens: int) -> Dict[str, int]:
    track = control_state.get('track', 'fast')
    if track == 'deep':
        return {
            'system_and_constraints': int(total_budget_tokens * 0.25),
            'working_state': int(total_budget_tokens * 0.25),
            'evidence_and_memory': int(total_budget_tokens * 0.35),
            'response_margin': total_budget_tokens - int(total_budget_tokens * 0.85),
        }
    return {
        'system_and_constraints': int(total_budget_tokens * 0.30),
        'working_state': int(total_budget_tokens * 0.20),
        'evidence_and_memory': int(total_budget_tokens * 0.20),
        'response_margin': total_budget_tokens - int(total_budget_tokens * 0.70),
    }
