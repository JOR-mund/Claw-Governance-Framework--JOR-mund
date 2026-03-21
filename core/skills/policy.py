from __future__ import annotations

from typing import Any, Dict

from .registry import SkillManifest


def evaluate_skill_policy(skill: SkillManifest, profile: Dict[str, Any]) -> Dict[str, Any]:
    blocked = set(profile.get('blocked_skills', []))
    requires_approval = set(profile.get('approval_required_skills', []))
    if skill.skill_id in blocked:
        return {'effect': 'deny', 'reason': 'skill blocked by profile'}
    if skill.skill_id in requires_approval:
        return {'effect': 'require_approval', 'approval_level': 'operator'}
    return {'effect': 'allow', 'reason': 'skill allowed by profile'}
