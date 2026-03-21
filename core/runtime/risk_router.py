from __future__ import annotations
from typing import Dict, Any


def classify_track(intent: Dict[str, Any]) -> str:
    capability = intent.get("capability")
    if capability in {"write", "execute", "communicate", "admin"}:
        return "deep"
    return "fast"
