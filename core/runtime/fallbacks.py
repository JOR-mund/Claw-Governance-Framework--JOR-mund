from __future__ import annotations

from typing import Any, Dict

from .error_policy import resolve_fallback


def apply_fallback(runtime_state: Dict[str, Any], failure_type: str, *, overrides: Dict[str, Dict[str, Any]] | None = None) -> Dict[str, Any]:
    decision = resolve_fallback(failure_type, overrides=overrides)
    updated = dict(runtime_state)
    updated['fallback'] = decision
    action = decision['action']

    if action == 'degrade':
        updated['degraded_mode'] = True
        updated['status'] = updated.get('status', 'running')
    elif action == 'switch_mode':
        updated['track'] = 'deep'
        updated['status'] = updated.get('status', 'running')
    elif action == 'retry':
        updated['status'] = 'retry'
    elif action == 'partial':
        updated['status'] = 'partial'
    elif action == 'audit_only':
        updated['status'] = 'audit_only'
    else:
        updated['status'] = 'blocked'
    return updated
