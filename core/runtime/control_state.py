from __future__ import annotations
from typing import Any, Dict
from .models import TaskContract


def build_control_state(request_id: str, session_id: str, contract: TaskContract) -> Dict[str, Any]:
    return {
        "request_id": request_id,
        "session_id": session_id,
        "task_goal": contract.goal,
        "scope": contract.scope,
        "constraints": contract.constraints,
        "acceptance_criteria": contract.acceptance_criteria,
        "risk_level": contract.risk_hint,
        "track": "fast" if contract.risk_hint == "low" else "deep",
        "current_phase": "understand",
        "evidence_refs": [],
        "candidate_actions": [],
        "approved_actions": [],
        "budget_state": {"token_budget_remaining": contract.constraints.get("max_budget_tokens", 20000), "tool_budget_remaining": contract.constraints.get("max_tool_calls", 3)},
        "approval_state": {"required_level": "none", "status": "not_required"},
        "status": "running",
    }
