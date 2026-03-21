from __future__ import annotations

from typing import Any, Dict

from .registry import SkillRegistry, SkillManifest


def resolve_skill(registry: SkillRegistry, query: Dict[str, Any]) -> SkillManifest | None:
    requested_caps = set(query.get('capabilities', []))
    allowed_status = query.get('status', 'enabled')
    best: SkillManifest | None = None
    best_score = -1
    for skill in registry.list_all():
        if skill.status != allowed_status:
            continue
        score = len(requested_caps.intersection(skill.capabilities))
        if score > best_score:
            best, best_score = skill, score
    return best
