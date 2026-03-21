import tempfile
import unittest
from pathlib import Path

from core.memory.models import MemoryRecord
from core.memory.persistent_store import JsonFileMemoryStore
from core.memory.ttl import apply_default_ttl, is_memory_expired
from core.memory.eviction import pick_eviction_candidates
from core.memory.semantic_retrieval import semantic_rank_memory
from core.context.semantic import semantic_rank_context_items


class FakeEmbeddingProvider:
    def embed(self, text: str):
        text = text.lower()
        return [
            1.0 if 'workspace' in text else 0.0,
            1.0 if 'qclaw' in text else 0.0,
            1.0 if 'patch' in text else 0.0,
        ]


class DotProductScorer:
    def similarity(self, left, right) -> float:
        return sum(a * b for a, b in zip(left, right))


class TestMemoryTtlAndSemantic(unittest.TestCase):
    def test_default_ttl_and_expiry(self):
        record = MemoryRecord(memory_id='m1', memory_type='episodic', content='temporary finding')
        apply_default_ttl(record, now_iso='2026-03-01T00:00:00+00:00')
        self.assertIsNotNone(record.expires_at)
        self.assertFalse(is_memory_expired(record, now_iso='2026-03-10T00:00:00+00:00'))
        self.assertTrue(is_memory_expired(record, now_iso='2026-03-20T00:00:00+00:00'))

    def test_eviction_prefers_high_value_records(self):
        records = [
            MemoryRecord(memory_id='user-1', memory_type='user', content='stable preference', confidence='high', last_accessed_at='2026-03-20T00:00:00+00:00'),
            MemoryRecord(memory_id='epi-1', memory_type='episodic', content='old task note', confidence='low', last_accessed_at='2025-01-01T00:00:00+00:00'),
            MemoryRecord(memory_id='proj-1', memory_type='project', content='repo convention', confidence='high', last_accessed_at='2026-03-18T00:00:00+00:00'),
        ]
        keep, evicted = pick_eviction_candidates(records, max_records=2, now_iso='2026-03-21T00:00:00+00:00')
        self.assertEqual({r.memory_id for r in keep}, {'user-1', 'proj-1'})
        self.assertEqual({r.memory_id for r in evicted}, {'epi-1'})

    def test_persistent_store_compaction(self):
        with tempfile.TemporaryDirectory() as td:
            store = JsonFileMemoryStore(Path(td) / 'mem.jsonl', max_records=2)
            store.add(MemoryRecord(memory_id='keep-1', memory_type='user', content='preference', confidence='high', last_accessed_at='2026-03-20T00:00:00+00:00'))
            store.add(MemoryRecord(memory_id='drop-1', memory_type='episodic', content='temporary scratchpad', confidence='low', last_accessed_at='2025-01-01T00:00:00+00:00'))
            store.add(MemoryRecord(memory_id='keep-2', memory_type='project', content='workspace convention', confidence='high', last_accessed_at='2026-03-19T00:00:00+00:00'))
            ids = {record.memory_id for record in store.list_all()}
            self.assertEqual(ids, {'keep-1', 'keep-2'})

    def test_semantic_memory_ranking_interface(self):
        provider = FakeEmbeddingProvider()
        scorer = DotProductScorer()
        records = [
            MemoryRecord(memory_id='m1', memory_type='project', content='qclaw workspace patch rules'),
            MemoryRecord(memory_id='m2', memory_type='project', content='calendar scheduling preferences'),
        ]
        hits = semantic_rank_memory('qclaw patch workspace', records, provider, scorer)
        self.assertEqual(hits[0].memory_id, 'm1')
        self.assertGreater(hits[0].score, hits[1].score)

    def test_semantic_context_ranking_interface(self):
        provider = FakeEmbeddingProvider()
        scorer = DotProductScorer()
        items = [
            {'kind': 'memory', 'content': 'qclaw workspace patch flow'},
            {'kind': 'history', 'content': 'unrelated weekly summary'},
        ]
        hits = semantic_rank_context_items('qclaw patch workspace', items, provider, scorer)
        self.assertEqual(hits[0].item['kind'], 'memory')
        self.assertGreater(hits[0].score, hits[1].score)


if __name__ == '__main__':
    unittest.main()
