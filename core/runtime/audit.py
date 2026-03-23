from __future__ import annotations
from typing import Any, Dict
from hashlib import sha256
from datetime import datetime, timezone
from uuid import uuid4
import json


def make_audit_event(event_type: str, actor: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return {
        "event_id": str(uuid4()),
        "event_type": event_type,
        "actor": actor,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "payload": payload,
        "payload_hash": sha256(raw).hexdigest(),
    }
