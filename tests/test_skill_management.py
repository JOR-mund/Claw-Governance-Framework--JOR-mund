import unittest

from adapters.openclaw.adapter import OpenClawAdapter
from core.skills.compatibility import check_skill_compatibility
from core.skills.policy import evaluate_skill_policy
from core.skills.registry import SkillManifest, SkillRegistry
from core.skills.resolver import resolve_skill


class TestSkillManagement(unittest.TestCase):
    def test_registry_and_resolver(self):
        registry = SkillRegistry()
        registry.register(SkillManifest(skill_id='safe-reader', name='Safe Reader', version='0.1.0', capabilities=['read']))
        registry.register(SkillManifest(skill_id='runner', name='Runner', version='0.1.0', capabilities=['execute']))
        resolved = resolve_skill(registry, {'capabilities': ['execute']})
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.skill_id, 'runner')

    def test_skill_compatibility_and_policy(self):
        adapter = OpenClawAdapter()
        negotiation = adapter.negotiate_capabilities({'capabilities': ['read', 'execute']})
        skill = SkillManifest(skill_id='ops-runner', name='Ops Runner', version='0.1.0', capabilities=['execute'], required_host_features=['approval'])
        compat = check_skill_compatibility(skill, negotiation)
        self.assertTrue(compat['compatible'])
        decision = evaluate_skill_policy(skill, {'approval_required_skills': ['ops-runner']})
        self.assertEqual(decision['effect'], 'require_approval')


if __name__ == '__main__':
    unittest.main()
