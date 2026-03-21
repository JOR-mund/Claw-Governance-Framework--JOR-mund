import tempfile
import unittest
from pathlib import Path

from core.memory.models import MemoryRecord
from core.memory.persistent_store import JsonFileMemoryStore
from core.memory.retriever import retrieve_memory
from core.context.ranking import rank_context_items
from core.context.selector import select_context_items


class TestPersistentMemoryAndRanking(unittest.TestCase):
    def test_persistent_store_round_trip(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'memory.jsonl'
            store = JsonFileMemoryStore(path)
            store.add(MemoryRecord(
                memory_id='pm-1',
                memory_type='project',
                content='qclaw repo uses workspace/qclaw and prefers safe apply patch flow',
                tags=['qclaw', 'workspace'],
                source_refs=['doc://q1'],
                confidence='high',
                sensitivity='internal',
            ))
            reopened = JsonFileMemoryStore(path)
            result = retrieve_memory(reopened, 'qclaw workspace', memory_types=['project'])
            self.assertEqual(result['count'], 1)
            self.assertEqual(result['results'][0]['memory_id'], 'pm-1')

    def test_context_ranking_prioritizes_goal_and_phase_matches(self):
        items = [
            {'kind': 'history', 'content': 'old unrelated brainstorm', 'priority': 4, 'phases': ['plan']},
            {'kind': 'memory', 'content': 'qclaw workspace uses safe apply patch flow', 'priority': 3, 'phases': ['respond'], 'tags': ['qclaw', 'patch']},
            {'kind': 'constraint', 'content': 'stay inside workspace and avoid external network', 'priority': 5, 'phases': ['respond']},
        ]
        control_state = {
            'task_goal': 'summarize qclaw patch plan',
            'current_phase': 'respond',
            'track': 'deep',
            'constraints': {'workspace_only': True},
        }
        ranked = rank_context_items(items, control_state, query_text='qclaw patch workspace')
        self.assertIn(ranked[0]['kind'], {'constraint', 'memory'})
        selected = select_context_items(items, control_state, query_text='qclaw patch workspace')
        self.assertEqual(len(selected), 2)
        self.assertTrue(all(item['kind'] != 'history' for item in selected))


if __name__ == '__main__':
    unittest.main()
