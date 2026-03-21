from __future__ import annotations

from .registry import SkillManifest


def set_skill_state(skill: SkillManifest, state: str) -> SkillManifest:
    skill.status = state
    return skill


def skill_enabled(skill: SkillManifest) -> bool:
    return skill.status == 'enabled'
