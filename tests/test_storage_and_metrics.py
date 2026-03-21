import pathlib
import tempfile
import unittest

from core.memory.models import MemoryRecord, MemoryQuery
from core.metrics.counters import CounterRegistry
from core.metrics.exporters import export_metrics_snapshot
from core.metrics.timers import TimerRegistry
from core.metrics.token_stats import TokenStats
from core.storage.replay_store import ReplayStore
from core.storage.sqlite_audit_store import SQLiteAuditStore
from core.storage.sqlite_memory_store import SQLiteMemoryStore


class TestStorageAndMetrics(unittest.TestCase):
    def test_sqlite_memory_store_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SQLiteMemoryStore(pathlib.Path(tmp) / 'memory.db')
            store.add(MemoryRecord(memory_id='m1', memory_type='project', content='project rule for sandbox', tags=['sandbox']))
            results = store.search(MemoryQuery(query='sandbox', max_results=5))
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0].memory_id, 'm1')

    def test_audit_and_replay_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit = SQLiteAuditStore(pathlib.Path(tmp) / 'audit.db')
            audit.write({'event_id': 'e1', 'decision': 'allow'})
            self.assertEqual(audit.list_all()[0]['event_id'], 'e1')
            replay = ReplayStore(pathlib.Path(tmp) / 'replay.json')
            replay.put('r1', {'status': 'ok'})
            self.assertEqual(replay.get('r1')['status'], 'ok')

    def test_metrics_snapshot(self):
        counters = CounterRegistry()
        counters.inc('fallbacks')
        timers = TimerRegistry()
        timers.observe('execute', 0.25)
        stats = TokenStats(input_tokens=100, output_tokens=20)
        snapshot = export_metrics_snapshot(counters=counters.snapshot(), timers=timers.snapshot(), tokens=stats.__dict__)
        self.assertEqual(snapshot['counters']['fallbacks'], 1)
        self.assertIn('execute', snapshot['timers'])
        self.assertEqual(snapshot['tokens']['input_tokens'], 100)


if __name__ == '__main__':
    unittest.main()
