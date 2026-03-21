import unittest

from core.memory.models import MemoryRecord
from core.memory.conflict_detector import detect_memory_conflicts, reconcile_memory_records


class TestMemoryConflicts(unittest.TestCase):
    def test_detect_conflicts(self):
        records = [
            MemoryRecord(memory_id='m1', memory_type='project', content='Use guarded mode for deploys', tags=['deploy']),
            MemoryRecord(memory_id='m2', memory_type='project', content='Use safe mode for deploys', tags=['deploy']),
            MemoryRecord(memory_id='m3', memory_type='inference', content='Probably use safe mode for deploys', tags=['deploy']),
        ]
        conflicts = detect_memory_conflicts(records)
        self.assertGreaterEqual(len(conflicts), 2)

    def test_reconcile_prefers_stable_records(self):
        records = [
            MemoryRecord(memory_id='m1', memory_type='project', content='Use guarded mode for deploys', tags=['deploy'], confidence='high'),
            MemoryRecord(memory_id='m2', memory_type='inference', content='Probably use safe mode for deploys', tags=['deploy'], confidence='medium'),
        ]
        result = reconcile_memory_records(records)
        kept = {item['memory_id'] for item in result['keep']}
        suppressed = {item['memory_id'] for item in result['suppress']}
        self.assertIn('m1', kept)
        self.assertIn('m2', suppressed)


if __name__ == '__main__':
    unittest.main()
