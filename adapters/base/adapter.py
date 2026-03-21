from __future__ import annotations
from typing import Any, Dict, List


class BaseClawAdapter:
    host_name = "base"

    def load_workspace_contract(self) -> Dict[str, Any]:
        return {"files": ["AGENTS.md", "TOOLS.md", "HEARTBEAT.md", "BOOTSTRAP.md"]}

    def read_runtime_capabilities(self) -> List[str]:
        return ["read", "write", "execute", "communicate", "delegate"]

    def negotiate_capabilities(self, requested: Dict[str, Any] | None = None) -> Dict[str, Any]:
        requested = requested or {}
        available = self.read_runtime_capabilities()
        requested_caps = requested.get('capabilities', available)
        approved = [cap for cap in requested_caps if cap in available]
        unsupported = [cap for cap in requested_caps if cap not in available]
        return {
            'host_name': self.host_name,
            'available_capabilities': available,
            'approved_capabilities': approved,
            'unsupported_capabilities': unsupported,
            'supports': {
                'workflow': False,
                'plugin_hooks': False,
                'sandbox': False,
                'approval': True,
                'rollback': False,
                'replay': False,
                'semantic_relevance': False,
            },
        }

    def classify_tool_call(self, intent: Dict[str, Any]) -> Dict[str, Any]:
        return {"capability": intent["capability"], "action": intent["action"]}

    def request_approval(self, decision: Dict[str, Any]) -> Dict[str, Any]:
        level = decision.get("approval_level", "none")
        status = "approved" if level == "none" else "pending"
        return {"required_level": level, "status": status}

    def issue_lease(self, lease: Dict[str, Any]) -> Dict[str, Any]:
        return lease

    def execute_with_boundary(self, lease: Dict[str, Any], intent: Dict[str, Any]) -> Dict[str, Any]:
        allowed = lease.get("capability") == intent.get("capability") and lease.get("action") == intent.get("action")
        return {
            "capability": intent.get("capability"),
            "action": intent.get("action"),
            "resource_scope": intent.get("resource_scope", []),
            "result": "success" if allowed else "blocked",
            "host": self.host_name,
        }

    def run_postcheck(self, execution_record: Dict[str, Any]) -> Dict[str, Any]:
        return {"passed": execution_record.get("result") == "success", "errors": [] if execution_record.get("result") == "success" else ["execution blocked"]}

    def write_audit_event(self, event: Dict[str, Any]) -> Dict[str, Any]:
        return event

    def emit_final_response(self, response: Dict[str, Any]) -> Dict[str, Any]:
        return response
