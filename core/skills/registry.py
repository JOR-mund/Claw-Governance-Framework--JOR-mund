from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass
class SkillManifest:
    skill_id: str
    name: str
    version: str
    capabilities: list[str] = field(default_factory=list)
    required_host_features: list[str] = field(default_factory=list)
    min_framework_version: str = '0.1.0'
    status: str = 'enabled'
    metadata: Dict[str, Any] = field(default_factory=dict)


class SkillRegistry:
    def __init__(self) -> None:
        self._skills: Dict[str, SkillManifest] = {}

    def register(self, manifest: SkillManifest) -> None:
        self._skills[manifest.skill_id] = manifest

    def get(self, skill_id: str) -> SkillManifest | None:
        return self._skills.get(skill_id)

    def list_all(self) -> list[SkillManifest]:
        return list(self._skills.values())

    def disable(self, skill_id: str) -> bool:
        skill = self._skills.get(skill_id)
        if not skill:
            return False
        skill.status = 'disabled'
        return True
