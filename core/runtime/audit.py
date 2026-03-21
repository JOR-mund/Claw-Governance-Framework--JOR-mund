from __future__ import annotations
from typing import Any, Dict
from hashlib import sha256
import json


def make_audit_event(event_type: str, actor: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return {
        "event_type": event_type,
        "actor": actor,
        "payload": payload,
        "payload_hash": sha256(raw).hexdigest(),
    }
