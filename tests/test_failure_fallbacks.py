import unittest

from core.runtime.error_policy import resolve_fallback
from core.runtime.fallbacks import apply_fallback


class TestFailureFallbacks(unittest.TestCase):
    def test_dependency_failure_degrades(self):
        decision = resolve_fallback('dependency_unavailable')
        self.assertEqual(decision['action'], 'degrade')
        state = apply_fallback({'status': 'running', 'track': 'fast'}, 'dependency_unavailable')
        self.assertTrue(state['degraded_mode'])
        self.assertEqual(state['status'], 'running')

    def test_validation_failure_returns_partial(self):
        state = apply_fallback({'status': 'running'}, 'validation_failed')
        self.assertEqual(state['status'], 'partial')
        self.assertEqual(state['fallback']['failure_type'], 'validation_failed')

    def test_unknown_failure_blocks(self):
        decision = resolve_fallback('mystery_failure')
        self.assertEqual(decision['action'], 'block')
