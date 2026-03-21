from __future__ import annotations
from typing import Any, Dict
from uuid import uuid4
from datetime import datetime, timedelta, timezone


def issue_capability_lease(request_id: str, intent: Dict[str, Any], decision: Dict[str, Any]) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    return {
        "lease_id": str(uuid4()),
        "request_id": request_id,
        "issued_at": now.isoformat(),
        "expires_at": (now + timedelta(minutes=10)).isoformat(),
        "capability": intent["capability"],
        "action": intent["action"],
        "resource_scope": intent.get("resource_scope", []),
        "max_calls": 1,
        "risk_level": decision.get("risk", "low"),
        "approval_level": decision.get("approval_level", "none"),
        "postcheck_required": bool(decision.get("postcheck", False)),
    }
