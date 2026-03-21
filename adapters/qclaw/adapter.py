from __future__ import annotations
from typing import Any, Dict, List
from adapters.base.adapter import BaseClawAdapter


class QClawAdapter(BaseClawAdapter):
    host_name = "qclaw"

    def read_runtime_capabilities(self) -> List[str]:
        return ["read", "write", "execute", "communicate"]

    def negotiate_capabilities(self, requested: Dict[str, Any] | None = None) -> Dict[str, Any]:
        base = super().negotiate_capabilities(requested)
        base['supports'].update({
            'sandbox': True,
            'approval': True,
        })
        return base

    def map_policy_to_host(self, decision: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "sandbox.profile": "safe" if decision.get("risk") in {"low", "medium"} else "guarded",
            "approval.level": decision.get("approval_level", "none"),
        }
