import json
import pathlib
import unittest

from benchmarks.fallback_benchmark import benchmark_fallback
from benchmarks.profile_comparison import compare_profiles
from benchmarks.retrieval_benchmark import benchmark_retrieval
from benchmarks.token_benchmark import estimate_tokens

ROOT = pathlib.Path(__file__).resolve().parents[1]


class TestBenchmarksAndDocs(unittest.TestCase):
    def test_benchmark_helpers(self):
        self.assertGreater(estimate_tokens(['one two', 'three']), 0)
        self.assertEqual(benchmark_fallback('dependency_unavailable')['action'], 'degrade')
        self.assertEqual(benchmark_retrieval(['short chunk'], budget_tokens=128)['budget_tokens'], 128)

    def test_profile_comparison_and_security_docs(self):
        compared = compare_profiles(ROOT / 'profiles', ['safe-local-assistant', 'ops-agent'])
        self.assertIn('ops-agent', compared)
        for rel in [
            'docs/security/threat_model.md',
            'docs/security/trust_boundaries.md',
            'docs/security/attack_surfaces.md',
            'docs/security/memory_poisoning.md',
            'docs/security/fallback_safety_rules.md',
            'core/examples/example_skill_registry.json',
        ]:
            path = ROOT / rel
            self.assertTrue(path.exists(), str(path))
            if path.suffix == '.json':
                json.loads(path.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
