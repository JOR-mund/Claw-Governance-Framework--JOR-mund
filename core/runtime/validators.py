from __future__ import annotations
from typing import Any, Dict, List


def validate_final_response(payload: Dict[str, Any]) -> Dict[str, Any]:
    errors: List[str] = []
    if payload.get("status") not in {"success", "partial", "blocked", "failed"}:
        errors.append("invalid status")
    for idx, fact in enumerate(payload.get("facts", [])):
        if not fact.get("evidence_refs"):
            errors.append(f"fact[{idx}] missing evidence_refs")
    return {"passed": not errors, "errors": errors}


def validate_execution_record(record: Dict[str, Any], lease: Dict[str, Any]) -> Dict[str, Any]:
    errors: List[str] = []
    if record.get("capability") != lease.get("capability"):
        errors.append("capability mismatch")
    if record.get("action") != lease.get("action"):
        errors.append("action mismatch")
    return {"passed": not errors, "errors": errors}
