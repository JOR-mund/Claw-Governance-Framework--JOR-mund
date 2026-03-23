from __future__ import annotations
from typing import Any, Dict, List

# Sentinel origins that are always considered self-evidently sourced.
# "user" means the human explicitly asked to store this memory;
# "agent" means the agent's own reasoning produced it under supervision.
_SELF_EVIDENT_ORIGINS = {"user", "agent"}


def should_store_memory(
    candidate: Dict[str, Any],
    *,
    user_initiated: bool = False,
) -> Dict[str, Any]:
    """Decide whether *candidate* should be written to the memory store.

    Parameters
    ----------
    candidate:
        The memory record dict (keys mirror ``MemoryRecord`` fields).
    user_initiated:
        When ``True``, the write was explicitly requested by a human (e.g.
        via ``SimpleAgent.remember()``).  In that case missing ``source_refs``
        are acceptable — the human *is* the source.  The write policy still
        blocks on sensitivity and inference-approval checks regardless of
        this flag.
    """
    reasons: List[str] = []
    decision = True

    if candidate.get('sensitivity') in {'secret', 'credential'}:
        decision = False
        reasons.append('sensitive memory is not eligible for storage')
    if candidate.get('confidence') == 'low':
        decision = False
        reasons.append('low-confidence memory is not eligible for storage')

    # source_refs check: waived when the caller is the user/agent itself, OR
    # when at least one ref is a recognised self-evident origin.
    refs = candidate.get('source_refs') or []
    has_self_evident = any(r in _SELF_EVIDENT_ORIGINS for r in refs)
    if not user_initiated and not refs and not has_self_evident:
        decision = False
        reasons.append(
            'memory must include source_refs (or be user/agent-initiated)'
        )

    if candidate.get('memory_type') == 'inference' and not candidate.get('approved_for_memory', False):
        decision = False
        reasons.append('inferences require explicit approval before storage')

    return {'store': decision, 'reasons': reasons}
