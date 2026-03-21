"""
test_personal_fixes.py
Tests for the five personal-use fixes applied to CGF v1.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.runtime.policy_engine import evaluate_policy
from core.memory.models import MemoryRecord, MemoryQuery
from core.storage.sqlite_memory_store import SQLiteMemoryStore
from core.runtime.governance_profiles import load_governance_profile
from simple_agent import SimpleAgent


# ------------------------------------------------------------------ #
# Fix 1: policy_engine default allow+warn                            #
# ------------------------------------------------------------------ #
class TestPolicyEngineDefaultAllow(unittest.TestCase):
    def test_unknown_capability_allow_when_default_allow(self):
        policy = {"default_effect": "allow", "rules": []}
        intent = {"capability": "custom_tool", "action": "run", "risk_hint": "low"}
        result = evaluate_policy(intent, policy)
        self.assertEqual(result["effect"], "allow")
        self.assertIn("warning", result)
        self.assertIsNotNone(result["warning"])

    def test_unknown_capability_deny_when_default_deny(self):
        policy = {"default_effect": "deny", "rules": []}
        intent = {"capability": "custom_tool", "action": "run", "risk_hint": "low"}
        result = evaluate_policy(intent, policy)
        self.assertEqual(result["effect"], "deny")

    def test_known_capability_no_warning(self):
        policy = {
            "default_effect": "allow",
            "rules": [{"capability": "read", "effect": "allow", "risk": "low"}],
        }
        intent = {"capability": "read", "action": "read_file", "risk_hint": "low"}
        result = evaluate_policy(intent, policy)
        self.assertEqual(result["effect"], "allow")
        # No warning for a matched rule
        self.assertNotIn("warning", result)


# ------------------------------------------------------------------ #
# Fix 2: MemoryRecord namespace field + SQLiteMemoryStore isolation  #
# ------------------------------------------------------------------ #
class TestMemoryNamespace(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "test.db"

    def tearDown(self):
        self._tmp.cleanup()

    def test_namespace_default_is_default(self):
        rec = MemoryRecord(memory_id="m1", memory_type="user", content="hello")
        self.assertEqual(rec.namespace, "default")

    def test_namespace_stored_and_retrieved(self):
        store = SQLiteMemoryStore(self.db)
        store.add(MemoryRecord(memory_id="a1", memory_type="user", content="work note", namespace="work"))
        store.add(MemoryRecord(memory_id="b1", memory_type="user", content="personal note", namespace="personal"))

        work = store.search(MemoryQuery(query="note", max_results=10, namespace="work"))
        personal = store.search(MemoryQuery(query="note", max_results=10, namespace="personal"))
        all_ns = store.search(MemoryQuery(query="note", max_results=10, namespace=None))

        self.assertEqual(len(work), 1)
        self.assertEqual(work[0].memory_id, "a1")
        self.assertEqual(len(personal), 1)
        self.assertEqual(personal[0].memory_id, "b1")
        self.assertEqual(len(all_ns), 2)

    def test_list_all_namespace_filter(self):
        store = SQLiteMemoryStore(self.db)
        store.add(MemoryRecord(memory_id="x1", memory_type="user", content="x", namespace="ns1"))
        store.add(MemoryRecord(memory_id="x2", memory_type="user", content="y", namespace="ns2"))
        ns1 = store.list_all(namespace="ns1")
        self.assertEqual(len(ns1), 1)
        self.assertEqual(ns1[0].namespace, "ns1")


# ------------------------------------------------------------------ #
# Fix 3: personal profile loads and has expected keys                #
# ------------------------------------------------------------------ #
class TestPersonalProfile(unittest.TestCase):
    def setUp(self):
        self.profile_dir = Path(__file__).resolve().parents[1] / "profiles" / "personal"

    def test_profile_dir_exists(self):
        self.assertTrue(self.profile_dir.exists(), "profiles/personal/ directory must exist")

    def test_profile_loads(self):
        profile = load_governance_profile(self.profile_dir)
        self.assertIn("policy", profile)
        self.assertIn("features", profile)
        self.assertIn("memory", profile)

    def test_policy_default_effect_allow(self):
        profile = load_governance_profile(self.profile_dir)
        self.assertEqual(profile["policy"].get("default_effect"), "allow")

    def test_write_rule_is_not_deny(self):
        profile = load_governance_profile(self.profile_dir)
        rules = {r["capability"]: r for r in profile["policy"].get("rules", [])}
        write_rule = rules.get("write", {})
        self.assertNotEqual(write_rule.get("effect"), "deny",
                            "write should not be denied in personal profile")

    def test_memory_has_namespace(self):
        profile = load_governance_profile(self.profile_dir)
        self.assertIn("default_namespace", profile["memory"])


# ------------------------------------------------------------------ #
# Fix 4: SimpleAgent facade                                           #
# ------------------------------------------------------------------ #
class TestSimpleAgent(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        profile_dir = Path(__file__).resolve().parents[1] / "profiles" / "personal"
        self.agent = SimpleAgent(
            profile_dir=profile_dir,
            memory_db=Path(self._tmp.name) / "mem.db",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_run_read_succeeds(self):
        result = self.agent.run("test read", capability="read")
        self.assertEqual(result["status"], "success")

    def test_run_unknown_capability_warns_but_succeeds(self):
        result = self.agent.run("custom action", capability="my_custom_tool")
        # personal profile has default_effect=allow, so it should succeed with a warning
        self.assertEqual(result["status"], "success")
        self.assertIsNotNone(result.get("warning"))

    def test_remember_and_recall(self):
        self.agent.remember("I like dark mode.", tags=["preference"])
        hits = self.agent.recall("dark mode")
        self.assertTrue(len(hits) > 0)
        self.assertIn("dark mode", hits[0].content)

    def test_recall_respects_namespace(self):
        self.agent.remember("private note", tags=["private"])
        # A different namespace should not see it
        hits = self.agent.memory.search(MemoryQuery(query="private note", namespace="other"))
        self.assertEqual(len(hits), 0)

    def test_forget(self):
        rec = self.agent.remember("temporary thought")
        removed = self.agent.forget(rec.memory_id)
        self.assertTrue(removed)
        hits = self.agent.recall("temporary thought")
        self.assertEqual(len(hits), 0)

    def test_summary_returns_expected_keys(self):
        summary = self.agent.summary()
        for key in ("profile", "namespace", "session_id", "memory_count", "policy_default_effect"):
            self.assertIn(key, summary)


# ------------------------------------------------------------------ #
# Fix 5: cgf_init wizard generates valid profile                     #
# ------------------------------------------------------------------ #
class TestCgfInit(unittest.TestCase):
    def test_wizard_module_importable(self):
        import importlib
        mod = importlib.import_module("cgf_init")
        self.assertTrue(callable(getattr(mod, "wizard", None)))


if __name__ == "__main__":
    unittest.main()
