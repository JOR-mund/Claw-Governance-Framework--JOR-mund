import json
import pathlib
import unittest

from core.runtime.models import TaskContract
from core.runtime.control_state import build_control_state
from core.runtime.risk_router import classify_track
from core.runtime.policy_engine import evaluate_policy
from core.runtime.lease import issue_capability_lease
from core.runtime.validators import validate_execution_record, validate_final_response
from adapters.openclaw.adapter import OpenClawAdapter
from adapters.qclaw.adapter import QClawAdapter

ROOT = pathlib.Path(__file__).resolve().parents[1]


class TestCoreFlow(unittest.TestCase):
    def setUp(self):
        self.policy = json.loads((ROOT / 'core' / 'examples' / 'example_policy.json').read_text())

    def test_build_control_state(self):
        contract = TaskContract(
            goal='Read workspace logs',
            scope={'workspace_paths': ['workspace/**']},
            constraints={'max_tool_calls': 3, 'max_budget_tokens': 9000},
            acceptance_criteria=['stay in workspace'],
            risk_hint='low',
        )
        state = build_control_state('r1', 's1', contract)
        self.assertEqual(state['task_goal'], 'Read workspace logs')
        self.assertEqual(state['track'], 'fast')

    def test_deep_track_and_lease(self):
        intent = {'capability': 'execute', 'action': 'run_command', 'resource_scope': ['workspace/**'], 'params': {'command': 'pytest'}, 'risk_hint': 'high'}
        self.assertEqual(classify_track(intent), 'deep')
        decision = evaluate_policy(intent, self.policy)
        self.assertEqual(decision['effect'], 'require_approval')
        lease = issue_capability_lease('req-1', intent, decision)
        self.assertEqual(lease['capability'], 'execute')
        self.assertEqual(lease['approval_level'], 'operator')

    def test_openclaw_adapter_smoke(self):
        adapter = OpenClawAdapter()
        intent = {'capability': 'read', 'action': 'read_file', 'resource_scope': ['workspace/**'], 'params': {'path': 'workspace/a.txt'}}
        decision = evaluate_policy(intent, self.policy)
        lease = issue_capability_lease('req-2', intent, decision)
        record = adapter.execute_with_boundary(lease, intent)
        report = validate_execution_record(record, lease)
        self.assertTrue(report['passed'])
        self.assertEqual(record['host'], 'openclaw')

    def test_qclaw_adapter_smoke(self):
        adapter = QClawAdapter()
        intent = {'capability': 'read', 'action': 'read_file', 'resource_scope': ['workspace/**'], 'params': {'path': 'workspace/a.txt'}}
        decision = evaluate_policy(intent, self.policy)
        lease = issue_capability_lease('req-3', intent, decision)
        record = adapter.execute_with_boundary(lease, intent)
        self.assertEqual(record['result'], 'success')
        self.assertEqual(record['host'], 'qclaw')

    def test_final_response_validation(self):
        response = {
            'status': 'success',
            'summary': 'Read one file in scope.',
            'facts': [{'claim': 'File was read.', 'evidence_refs': ['tool://read/1']}],
            'inferences': [{'statement': 'Workspace is accessible.', 'confidence': 'medium'}],
            'actions_taken': ['read_file'],
        }
        report = validate_final_response(response)
        self.assertTrue(report['passed'])


if __name__ == '__main__':
    unittest.main()
