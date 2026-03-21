from __future__ import annotations

from typing import Any, Dict

DEFAULT_FALLBACK_MATRIX: Dict[str, Dict[str, Any]] = {
    'capability_missing': {'action': 'degrade', 'reason': 'requested host capability is unavailable', 'safe_to_continue': True},
    'dependency_unavailable': {'action': 'degrade', 'reason': 'optional subsystem is unavailable', 'safe_to_continue': True},
    'data_invalid': {'action': 'block', 'reason': 'required governance data is invalid', 'safe_to_continue': False},
    'execution_failed': {'action': 'retry', 'reason': 'execution failed before producing a valid result', 'safe_to_continue': False},
    'validation_failed': {'action': 'partial', 'reason': 'validation rejected the output', 'safe_to_continue': False},
    'budget_exceeded': {'action': 'partial', 'reason': 'budget exhausted before completion', 'safe_to_continue': False},
    'approval_timeout': {'action': 'block', 'reason': 'approval did not complete in time', 'safe_to_continue': False},
    'rollback_unavailable': {'action': 'audit_only', 'reason': 'rollback not supported by this host', 'safe_to_continue': False},
}


def resolve_fallback(failure_type: str, *, overrides: Dict[str, Dict[str, Any]] | None = None) -> Dict[str, Any]:
    matrix = dict(DEFAULT_FALLBACK_MATRIX)
    if overrides:
        matrix.update(overrides)
    decision = matrix.get(failure_type, {'action': 'block', 'reason': 'unknown failure type', 'safe_to_continue': False})
    return {'failure_type': failure_type, **decision}
