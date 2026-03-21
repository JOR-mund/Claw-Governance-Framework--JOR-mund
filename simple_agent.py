"""
cgfwork.simple_agent
~~~~~~~~~~~~~~~~~~~~

A one-call facade over the CGF pipeline designed for personal / interactive use.

Instead of manually wiring TaskContract → ControlState → PolicyEngine → Lease →
Adapter → Validator → AuditEvent, you can do:

    from cgfwork.simple_agent import SimpleAgent

    agent = SimpleAgent()                       # uses 'personal' profile by default
    result = agent.run("Read workspace/readme.md", capability="read")
    print(result["status"], result.get("warning"))

The agent also wires up a persistent SQLite memory store under ~/.cgfwork/memory.db
so memories survive across sessions without any extra setup.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Allow running from the repo root without installing
_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import uuid
from typing import Any, Dict

from core.runtime.models import TaskContract
from core.runtime.control_state import build_control_state
from core.runtime.policy_engine import evaluate_policy
from core.runtime.lease import issue_capability_lease
from core.runtime.governance_profiles import load_governance_profile
from core.memory.models import MemoryRecord, MemoryQuery
from core.storage.sqlite_memory_store import SQLiteMemoryStore
from adapters.base.adapter import BaseClawAdapter


_DEFAULT_PROFILE_DIR = _ROOT / "profiles" / "personal"
_DEFAULT_DB_PATH = Path.home() / ".cgfwork" / "memory.db"


class SimpleAgent:
    """
    A personal-use facade over CGF.

    Parameters
    ----------
    profile_dir : path to a CGF profile directory (default: profiles/personal)
    memory_db   : path to the SQLite memory database (default: ~/.cgfwork/memory.db)
    adapter     : a BaseClawAdapter subclass instance (default: BaseClawAdapter)
    namespace   : memory namespace for this agent instance (default: from profile or "personal")
    """

    def __init__(
        self,
        profile_dir: str | Path | None = None,
        memory_db: str | Path | None = None,
        adapter: BaseClawAdapter | None = None,
        namespace: str | None = None,
    ) -> None:
        self.profile_dir = Path(profile_dir or _DEFAULT_PROFILE_DIR)
        self.profile = load_governance_profile(self.profile_dir)
        self.policy = self.profile.get("policy", {"default_effect": "allow", "rules": []})
        self._memory_cfg = self.profile.get("memory", {})
        self.namespace = namespace or self._memory_cfg.get("default_namespace", "personal")

        db_path = Path(memory_db or _DEFAULT_DB_PATH)
        self.memory = SQLiteMemoryStore(db_path)
        self.adapter = adapter or BaseClawAdapter()
        self._session_id = str(uuid.uuid4())

    # ------------------------------------------------------------------ #
    # Public API                                                           #
    # ------------------------------------------------------------------ #

    def run(
        self,
        goal: str,
        capability: str = "read",
        action: str = "run",
        resource_scope: list[str] | None = None,
        params: dict[str, Any] | None = None,
        risk_hint: str = "low",
    ) -> Dict[str, Any]:
        """
        Execute a single governed action and return the full result dict.

        Keys in the result
        ------------------
        status      : "success" | "blocked" | "degraded"
        warning     : str | None  — set when the capability was not in policy rules
        decision    : policy decision dict
        execution   : execution record from the adapter
        postcheck   : postcheck report
        request_id  : unique ID for this invocation
        """
        request_id = str(uuid.uuid4())
        contract = TaskContract(
            goal=goal,
            scope={"resource_scope": resource_scope or []},
            constraints=self.profile.get("context", {}).get("max_context_tokens", 8000) and {},
            acceptance_criteria=[],
            risk_hint=risk_hint,
        )
        _state = build_control_state(request_id, self._session_id, contract)

        intent: Dict[str, Any] = {
            "capability": capability,
            "action": action,
            "resource_scope": resource_scope or [],
            "params": params or {},
            "risk_hint": risk_hint,
        }

        decision = evaluate_policy(intent, self.policy)

        # Warn but don't stop on unmatched rules when default_effect is "allow"
        warning = decision.get("warning")

        if decision["effect"] == "deny":
            return {
                "status": "blocked",
                "warning": warning,
                "decision": decision,
                "execution": None,
                "postcheck": None,
                "request_id": request_id,
            }

        # Approval: personal profile maps "operator" → "user" (same person)
        approval = self.adapter.request_approval(decision)
        if approval["status"] == "pending":
            # Interactive confirmation for personal use
            try:
                prompt_msg = (
                    self.profile.get("approval", {})
                    .get("levels", {})
                    .get(decision.get("approval_level", "user"), {})
                    .get("prompt", f"Allow '{capability}' action? [y/N]: ")
                )
                answer = input(prompt_msg).strip().lower()
            except (EOFError, OSError):
                answer = "n"
            if answer not in ("y", "yes"):
                return {
                    "status": "blocked",
                    "warning": "User declined approval.",
                    "decision": decision,
                    "execution": None,
                    "postcheck": None,
                    "request_id": request_id,
                }

        lease = issue_capability_lease(request_id, intent, decision)
        execution = self.adapter.execute_with_boundary(lease, intent)
        postcheck = self.adapter.run_postcheck(execution)

        status = "success" if postcheck["passed"] else "degraded"
        return {
            "status": status,
            "warning": warning,
            "decision": decision,
            "execution": execution,
            "postcheck": postcheck,
            "request_id": request_id,
        }

    # ------------------------------------------------------------------ #
    # Memory helpers                                                       #
    # ------------------------------------------------------------------ #

    def remember(
        self,
        content: str,
        memory_type: str = "user",
        tags: list[str] | None = None,
        memory_id: str | None = None,
    ) -> MemoryRecord:
        """Store a memory in the personal namespace."""
        record = MemoryRecord(
            memory_id=memory_id or str(uuid.uuid4()),
            memory_type=memory_type,
            content=content,
            tags=tags or [],
            source_refs=[],
            namespace=self.namespace,
        )
        self.memory.add(record)
        return record

    def recall(
        self,
        query: str,
        memory_types: list[str] | None = None,
        max_results: int = 5,
        all_namespaces: bool = False,
    ) -> list[MemoryRecord]:
        """Retrieve memories from the personal namespace (or all namespaces)."""
        q = MemoryQuery(
            query=query,
            memory_types=memory_types or [],
            max_results=max_results,
            namespace=None if all_namespaces else self.namespace,
        )
        return self.memory.search(q)

    def forget(self, memory_id: str) -> bool:
        """Delete a single memory record."""
        return self.memory.delete(memory_id)

    # ------------------------------------------------------------------ #
    # Convenience                                                          #
    # ------------------------------------------------------------------ #

    def summary(self) -> Dict[str, Any]:
        """Return a brief summary of the agent's current configuration."""
        all_memories = self.memory.list_all(namespace=self.namespace)
        return {
            "profile": str(self.profile_dir.name),
            "namespace": self.namespace,
            "session_id": self._session_id,
            "memory_count": len(all_memories),
            "policy_default_effect": self.policy.get("default_effect", "deny"),
            "policy_rules": len(self.policy.get("rules", [])),
        }
