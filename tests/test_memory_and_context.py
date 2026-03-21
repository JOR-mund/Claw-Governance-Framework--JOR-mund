import json
import pathlib
import unittest

from core.memory.models import MemoryRecord
from core.memory.store import InMemoryMemoryStore
from core.memory.write_policy import should_store_memory
from core.memory.retriever import retrieve_memory
from core.context.selector import select_context_items
from core.context.pruner import prune_context_items
from core.context.summarizer import summarize_context_items
from core.context.budgeter import allocate_context_budget

ROOT = pathlib.Path(__file__).resolve().parents[1]


class TestMemoryAndContext(unittest.TestCase):
    def test_memory_write_policy_blocks_sensitive_and_unverified(self):
        report = should_store_memory(
            {
                'memory_type': 'inference',
                'content': 'Probably use command X',
                'source_refs': [],
                'confidence': 'low',
                'sensitivity': 'credential',
            }
        )
        self.assertFalse(report['store'])
        self.assertGreaterEqual(len(report['reasons']), 3)

    def test_memory_retrieval_filters_sensitivity(self):
        store = InMemoryMemoryStore()
        store.add(MemoryRecord(memory_id='1', memory_type='project', content='Falcon uses workspace/falcon', tags=['falcon'], source_refs=['doc://1'], confidence='high', sensitivity='internal'))
        store.add(MemoryRecord(memory_id='2', memory_type='project', content='API token abc', tags=['secret'], source_refs=['doc://2'], confidence='high', sensitivity='secret'))
        result = retrieve_memory(store, 'falcon workspace', memory_types=['project'])
        self.assertEqual(result['count'], 1)
        self.assertEqual(result['results'][0]['memory_id'], '1')

    def test_context_selection_pruning_and_summary(self):
        items = json.loads((ROOT / 'core' / 'examples' / 'context' / 'example_context_items.json').read_text())
        state = {'current_phase': 'respond', 'track': 'deep'}
        selected = select_context_items(items, state)
        self.assertEqual(len(selected), 2)
        kept, used = prune_context_items(selected, max_tokens=20)
        self.assertGreaterEqual(len(kept), 1)
        self.assertGreater(used, 0)
        summary = summarize_context_items(kept)
        self.assertIn('included_items', summary)
        self.assertTrue(summary['summary'])

    def test_context_budget_differs_by_track(self):
        fast = allocate_context_budget({'track': 'fast'}, 1000)
        deep = allocate_context_budget({'track': 'deep'}, 1000)
        self.assertGreater(deep['evidence_and_memory'], fast['evidence_and_memory'])


if __name__ == '__main__':
    unittest.main()
