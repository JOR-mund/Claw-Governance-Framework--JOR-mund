from __future__ import annotations
from typing import Any, Dict


def evaluate_policy(intent: Dict[str, Any], policy: Dict[str, Any]) -> Dict[str, Any]:
    for rule in policy.get("rules", []):
        if rule.get("capability") != intent.get("capability"):
            continue
        effect = rule.get("effect", "deny")
        result = {
            "capability": intent.get("capability"),
            "effect": effect,
            "risk": rule.get("risk", intent.get("risk_hint", "low")),
            "approval_level": rule.get("approval_level", "none"),
            "postcheck": rule.get("postcheck", False),
            "matched_rule": rule,
        }
        return result
    # Personal-friendly default: allow with warning instead of hard deny
    permissive = policy.get("default_effect", "deny") == "allow"
    return {
        "capability": intent.get("capability"),
        "effect": "allow" if permissive else "deny",
        "risk": "low" if permissive else "critical",
        "approval_level": "none",
        "postcheck": permissive,
        "matched_rule": None,
        "warning": f"Capability '{intent.get('capability')}' is not defined in policy rules; "
                   f"{'allowed with postcheck' if permissive else 'denied by default'}.",
    }
