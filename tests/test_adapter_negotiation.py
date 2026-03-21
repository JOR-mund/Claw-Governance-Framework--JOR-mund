import unittest

from adapters.openclaw.adapter import OpenClawAdapter
from adapters.qclaw.adapter import QClawAdapter


class TestAdapterNegotiation(unittest.TestCase):
    def test_openclaw_negotiation(self):
        adapter = OpenClawAdapter()
        result = adapter.negotiate_capabilities({'capabilities': ['read', 'workflow', 'admin']})
        self.assertIn('read', result['approved_capabilities'])
        self.assertIn('admin', result['approved_capabilities'])
        self.assertIn('workflow', result['unsupported_capabilities'])
        self.assertTrue(result['supports']['workflow'])

    def test_qclaw_negotiation(self):
        adapter = QClawAdapter()
        result = adapter.negotiate_capabilities({'capabilities': ['read', 'admin']})
        self.assertEqual(result['approved_capabilities'], ['read'])
        self.assertIn('admin', result['unsupported_capabilities'])
        self.assertTrue(result['supports']['sandbox'])
        self.assertFalse(result['supports']['workflow'])


if __name__ == '__main__':
    unittest.main()
