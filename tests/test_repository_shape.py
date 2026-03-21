import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class TestRepositoryShape(unittest.TestCase):
    def test_expected_directories_exist(self):
        expected = [
            ROOT / 'core' / 'schemas',
            ROOT / 'core' / 'policy',
            ROOT / 'adapters' / 'openclaw',
            ROOT / 'adapters' / 'qclaw',
            ROOT / 'profiles' / 'local-dev',
            ROOT / 'profiles' / 'safe-local-assistant',
            ROOT / 'tests',
            ROOT / 'core' / 'skills',
            ROOT / 'core' / 'storage',
            ROOT / 'core' / 'metrics',
            ROOT / 'benchmarks',
            ROOT / 'docs' / 'security',
        ]
        for path in expected:
            self.assertTrue(path.exists(), str(path))

    def test_example_json_loads(self):
        for rel in [
            'core/examples/example_task_contract.json',
            'core/examples/example_policy.json',
            'adapters/openclaw/example_mapping.json',
            'adapters/qclaw/example_mapping.json',
            'core/examples/memory/example_memory_records.json',
            'core/examples/context/example_context_items.json',
            'core/examples/example_skill_registry.json',
        ]:
            with open(ROOT / rel, 'r', encoding='utf-8') as fh:
                json.load(fh)


if __name__ == '__main__':
    unittest.main()
