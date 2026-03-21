import pathlib
import unittest

from core.runtime.governance_profiles import load_governance_profile

ROOT = pathlib.Path(__file__).resolve().parents[1]


class TestGovernanceProfiles(unittest.TestCase):
    def test_template_profiles_load(self):
        for name in [
            'safe-local-assistant',
            'coding-agent',
            'ops-agent',
            'messaging-bot',
            'enterprise-review-mode',
        ]:
            profile = load_governance_profile(ROOT / 'profiles' / name)
            self.assertIn('features', profile)
            self.assertIn('policy', profile)
            self.assertIn('approval', profile)
            self.assertIn('memory', profile)
            self.assertIn('context', profile)
            self.assertIn('readme', profile)

    def test_ops_profile_prefers_semantic(self):
        profile = load_governance_profile(ROOT / 'profiles' / 'ops-agent')
        self.assertTrue(profile['context']['semantic'])
        self.assertEqual(profile['features']['layer'], 'enhanced')
