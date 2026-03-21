from __future__ import annotations

from typing import Any, Dict

from .registry import SkillManifest


def check_skill_compatibility(skill: SkillManifest, host_negotiation: Dict[str, Any]) -> Dict[str, Any]:
    supports = host_negotiation.get('supports', {})
    missing_features = [feature for feature in skill.required_host_features if not supports.get(feature, False)]
    approved_caps = set(host_negotiation.get('approved_capabilities', []))
    missing_caps = [cap for cap in skill.capabilities if cap not in approved_caps]
    compatible = not missing_features and not missing_caps and skill.status == 'enabled'
    return {
        'skill_id': skill.skill_id,
        'compatible': compatible,
        'missing_features': missing_features,
        'missing_capabilities': missing_caps,
    }
