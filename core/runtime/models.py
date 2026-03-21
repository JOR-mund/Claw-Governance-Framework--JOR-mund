from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class TaskContract:
    goal: str
    scope: Dict[str, Any]
    constraints: Dict[str, Any]
    acceptance_criteria: List[str] = field(default_factory=list)
    risk_hint: str = "low"


@dataclass
class ExecutionIntent:
    capability: str
    action: str
    resource_scope: List[str]
    params: Dict[str, Any]
    risk_hint: str = "low"
