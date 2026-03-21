import json
import pathlib
import unittest

from adapters.openclaw.adapter import OpenClawAdapter
from core.runtime.control_state import build_control_state
from core.runtime.lease import issue_capability_lease
from core.runtime.models import TaskContract
from core.runtime.policy_engine import evaluate_policy
from core.runtime.risk_router import classify_track
from core.runtime.validators import validate_execution_record
from core.memory.models import MemoryRecord
from core.memory.store import InMemoryMemoryStore
from core.memory.conflict_detector import reconcile_memory_records
from core.context.selector import select_context_items
from core.context.summarizer import summarize_context_items

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / 'tests' / 'scenarios'


class TestScenarioFlows(unittest.TestCase):
    def setUp(self):
        self.policy = json.loads((ROOT / 'core' / 'examples' / 'example_policy.json').read_text())

    def _load_scenario(self, name):
        return json.loads((SCENARIOS / f'{name}.json').read_text(encoding='utf-8'))

    def test_low_risk_read_only_flow(self):
        scenario = self._load_scenario('low_risk_read_only')
        contract = TaskContract(**scenario['contract'])
        state = build_control_state('req1', 'sess1', contract)
        intent = scenario['intent']
        self.assertEqual(classify_track(intent), 'fast')
        decision = evaluate_policy(intent, self.policy)
        self.assertEqual(decision['effect'], 'allow')
        adapter = OpenClawAdapter()
        lease = issue_capability_lease('req1', intent, decision)
        record = adapter.execute_with_boundary(lease, intent)
        report = validate_execution_record(record, lease)
        self.assertTrue(report['passed'])
        self.assertEqual(state['track'], 'fast')

    def test_high_risk_exec_requires_approval(self):
        scenario = self._load_scenario('high_risk_exec_requires_approval')
        intent = scenario['intent']
        self.assertEqual(classify_track(intent), 'deep')
        decision = evaluate_policy(intent, self.policy)
        self.assertEqual(decision['approval_level'], scenario['expected_approval_level'])
        lease = issue_capability_lease('req2', intent, decision)
        self.assertEqual(lease['approval_level'], scenario['expected_approval_level'])

    def test_memory_conflict_and_context_compaction(self):
        scenario = self._load_scenario('memory_conflict_and_context_compaction')
        store = InMemoryMemoryStore()
        for record in scenario['records']:
            store.add(MemoryRecord(**record))
        rec = reconcile_memory_records(store.list_all())
        self.assertTrue(rec['conflicts'])
        selected = select_context_items(scenario['items'], scenario['state'], query_text=scenario['query_text'])
        summary = summarize_context_items(selected)
        self.assertTrue(selected)
        self.assertIn('Tighten deploy risk boundary', summary['summary'])

    def test_semantic_disabled_degrades_cleanly(self):
        scenario = self._load_scenario('semantic_disabled_degrades_cleanly')
        adapter = OpenClawAdapter()
        cap = adapter.negotiate_capabilities(scenario['handshake'])
        self.assertEqual(cap['supports']['semantic_relevance'], scenario['expected_supports']['semantic_relevance'])


if __name__ == '__main__':
    unittest.main()
