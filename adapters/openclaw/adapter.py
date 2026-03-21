from __future__ import annotations
from typing import Any, Dict, List
from adapters.base.adapter import BaseClawAdapter


class OpenClawAdapter(BaseClawAdapter):
    host_name = "openclaw"

    def read_runtime_capabilities(self) -> List[str]:
        return ["read", "write", "execute", "communicate", "delegate", "admin"]

    def negotiate_capabilities(self, requested: Dict[str, Any] | None = None) -> Dict[str, Any]:
        base = super().negotiate_capabilities(requested)
        base['supports'].update({
            'workflow': True,
            'plugin_hooks': True,
            'sandbox': True,
            'rollback': True,
            'replay': True,
        })
        return base

    def map_policy_to_host(self, decision: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "tools.profile": "minimal" if decision.get("risk") == "low" else "extended",
            "exec.approval": decision.get("approval_level", "none"),
        }
