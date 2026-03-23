"""
tests/test_heartbeat.py
~~~~~~~~~~~~~~~~~~~~~~~

Unit tests for core.runtime.heartbeat.HeartbeatMonitor.
Converted from pytest to stdlib unittest (no external dependencies).
"""
from __future__ import annotations

import sys
import time
import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.runtime.heartbeat import (
    HeartbeatMonitor,
    LeaseExpiredError,
    SessionNotFoundError,
    _validate_lease,
    default_monitor,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fresh_monitor(timeout: int = 60) -> HeartbeatMonitor:
    return HeartbeatMonitor(timeout_seconds=timeout)

def _sid() -> str:
    return str(uuid.uuid4())

def _expired_lease() -> dict:
    return {
        "lease_id": str(uuid.uuid4()),
        "expires_at": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),
    }

def _valid_lease() -> dict:
    return {
        "lease_id": str(uuid.uuid4()),
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
    }


# ---------------------------------------------------------------------------
# Construction / validation
# ---------------------------------------------------------------------------

class TestConstruction(unittest.TestCase):
    def test_valid_timeout(self):
        m = HeartbeatMonitor(timeout_seconds=30)
        self.assertEqual(m.timeout_seconds, 30)

    def test_zero_timeout_raises(self):
        with self.assertRaises(ValueError):
            HeartbeatMonitor(timeout_seconds=0)

    def test_negative_timeout_raises(self):
        with self.assertRaises(ValueError):
            HeartbeatMonitor(timeout_seconds=-5)

    def test_default_monitor_exists(self):
        self.assertIsInstance(default_monitor, HeartbeatMonitor)
        self.assertEqual(default_monitor.timeout_seconds, 60)


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

class TestRegistration(unittest.TestCase):
    def setUp(self):
        self.monitor = _fresh_monitor()
        self.sid = _sid()

    def test_register_new_session(self):
        self.monitor.register(self.sid)
        self.assertTrue(self.monitor.is_alive(self.sid))

    def test_register_with_metadata(self):
        self.monitor.register(self.sid, metadata={"profile": "personal"})
        snap = self.monitor.status(self.sid)
        self.assertEqual(snap["metadata"]["profile"], "personal")

    def test_re_register_refreshes_timestamp(self):
        self.monitor.register(self.sid)
        snap1 = self.monitor.status(self.sid)
        time.sleep(0.05)
        self.monitor.register(self.sid)
        snap2 = self.monitor.status(self.sid)
        self.assertLess(snap2["age_seconds"], snap1["age_seconds"] + 0.05)

    def test_unregister_returns_true_when_present(self):
        self.monitor.register(self.sid)
        self.assertTrue(self.monitor.unregister(self.sid))

    def test_unregister_returns_false_when_absent(self):
        self.assertFalse(self.monitor.unregister(self.sid))

    def test_unknown_session_is_not_alive(self):
        self.assertFalse(self.monitor.is_alive(self.sid))

    def test_status_unknown_session_raises(self):
        with self.assertRaises(SessionNotFoundError):
            self.monitor.status(self.sid)


# ---------------------------------------------------------------------------
# Ping
# ---------------------------------------------------------------------------

class TestPing(unittest.TestCase):
    def setUp(self):
        self.monitor = _fresh_monitor()
        self.sid = _sid()

    def test_ping_returns_snapshot(self):
        self.monitor.register(self.sid)
        snap = self.monitor.ping(self.sid)
        self.assertEqual(snap["session_id"], self.sid)
        self.assertIn("last_seen", snap)
        self.assertIn("age_seconds", snap)

    def test_ping_unregistered_raises(self):
        with self.assertRaises(SessionNotFoundError):
            self.monitor.ping(self.sid)

    def test_ping_refreshes_last_seen(self):
        self.monitor.register(self.sid)
        time.sleep(0.05)
        snap = self.monitor.ping(self.sid)
        self.assertLess(snap["age_seconds"], 0.05 + 0.02)


# ---------------------------------------------------------------------------
# Lease validation
# ---------------------------------------------------------------------------

class TestLeaseValidation(unittest.TestCase):
    def setUp(self):
        self.monitor = _fresh_monitor()
        self.sid = _sid()

    def _make_lease(self, *, expired: bool = False) -> dict:
        delta = timedelta(minutes=-1) if expired else timedelta(minutes=10)
        return {
            "lease_id": str(uuid.uuid4()),
            "expires_at": (datetime.now(timezone.utc) + delta).isoformat(),
        }

    def test_valid_lease_does_not_raise(self):
        self.monitor.register(self.sid)
        snap = self.monitor.ping(self.sid, lease=self._make_lease(expired=False))
        self.assertEqual(snap["session_id"], self.sid)

    def test_expired_lease_raises(self):
        self.monitor.register(self.sid)
        with self.assertRaises(LeaseExpiredError):
            self.monitor.ping(self.sid, lease=self._make_lease(expired=True))

    def test_lease_skipped_when_track_leases_false(self):
        monitor = HeartbeatMonitor(timeout_seconds=60, track_leases=False)
        monitor.register(self.sid)
        snap = monitor.ping(self.sid, lease=self._make_lease(expired=True))
        self.assertEqual(snap["session_id"], self.sid)

    def test_lease_without_expires_at_is_ignored(self):
        self.monitor.register(self.sid)
        self.monitor.ping(self.sid, lease={"lease_id": "x"})

    def test_validate_lease_standalone_valid(self):
        lease = {"expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()}
        _validate_lease(lease)  # must not raise

    def test_validate_lease_standalone_expired(self):
        lease = {"expires_at": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()}
        with self.assertRaises(LeaseExpiredError):
            _validate_lease(lease)

    def test_validate_lease_no_field(self):
        _validate_lease({})  # must not raise

    def test_validate_lease_bad_format(self):
        _validate_lease({"expires_at": "not-a-date"})  # must not raise


# ---------------------------------------------------------------------------
# Staleness / liveness
# ---------------------------------------------------------------------------

class TestStaleness(unittest.TestCase):
    def test_fresh_session_is_alive(self):
        monitor = _fresh_monitor()
        sid = _sid()
        monitor.register(sid)
        self.assertTrue(monitor.is_alive(sid))
        self.assertFalse(monitor.is_stale(sid))

    def test_session_becomes_stale_after_timeout(self):
        monitor = HeartbeatMonitor(timeout_seconds=1)
        sid = _sid()
        monitor.register(sid)
        self.assertTrue(monitor.is_alive(sid))
        time.sleep(1.1)
        self.assertFalse(monitor.is_alive(sid))
        self.assertTrue(monitor.is_stale(sid))

    def test_ping_resets_staleness(self):
        monitor = HeartbeatMonitor(timeout_seconds=1)
        sid = _sid()
        monitor.register(sid)
        time.sleep(1.1)
        self.assertTrue(monitor.is_stale(sid))
        monitor.ping(sid)
        self.assertTrue(monitor.is_alive(sid))


# ---------------------------------------------------------------------------
# Eviction
# ---------------------------------------------------------------------------

class TestEviction(unittest.TestCase):
    def test_evict_present_session(self):
        monitor = _fresh_monitor()
        sid = _sid()
        monitor.register(sid)
        self.assertTrue(monitor.evict(sid))
        self.assertFalse(monitor.is_alive(sid))

    def test_evict_absent_session(self):
        monitor = _fresh_monitor()
        self.assertFalse(monitor.evict(_sid()))

    def test_evict_stale_removes_only_stale(self):
        monitor = HeartbeatMonitor(timeout_seconds=1)
        sid = _sid()
        fresh_id = _sid()
        monitor.register(sid)
        monitor.register(fresh_id)
        time.sleep(1.1)
        monitor.ping(fresh_id)
        evicted = monitor.evict_stale()
        self.assertIn(sid, evicted)
        self.assertNotIn(fresh_id, evicted)
        self.assertTrue(monitor.is_alive(fresh_id))

    def test_evict_stale_returns_empty_when_all_alive(self):
        monitor = _fresh_monitor()
        sid = _sid()
        monitor.register(sid)
        self.assertEqual(monitor.evict_stale(), [])


# ---------------------------------------------------------------------------
# List sessions
# ---------------------------------------------------------------------------

class TestListSessions(unittest.TestCase):
    def test_list_all_sessions(self):
        monitor = _fresh_monitor()
        ids = [_sid() for _ in range(3)]
        for i in ids:
            monitor.register(i)
        snaps = monitor.list_sessions()
        found = {s["session_id"] for s in snaps}
        self.assertTrue(set(ids).issubset(found))

    def test_list_only_stale(self):
        monitor = HeartbeatMonitor(timeout_seconds=1)
        sid = _sid()
        fresh_id = _sid()
        monitor.register(sid)
        monitor.register(fresh_id)
        time.sleep(1.1)
        monitor.ping(fresh_id)
        stale_snaps = monitor.list_sessions(only_stale=True)
        stale_ids = {s["session_id"] for s in stale_snaps}
        self.assertIn(sid, stale_ids)
        self.assertNotIn(fresh_id, stale_ids)


# ---------------------------------------------------------------------------
# Reset
# ---------------------------------------------------------------------------

class TestReset(unittest.TestCase):
    def test_reset_clears_all_sessions(self):
        monitor = _fresh_monitor()
        for _ in range(5):
            monitor.register(_sid())
        monitor.reset()
        self.assertEqual(monitor.list_sessions(), [])


# ---------------------------------------------------------------------------
# Thread-safety smoke test
# ---------------------------------------------------------------------------

class TestThreadSafety(unittest.TestCase):
    def test_concurrent_pings_do_not_corrupt(self):
        monitor = HeartbeatMonitor(timeout_seconds=60)
        session_ids = [_sid() for _ in range(10)]
        for sid in session_ids:
            monitor.register(sid)

        errors: list[Exception] = []

        def worker(s: str) -> None:
            try:
                for _ in range(50):
                    monitor.ping(s)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(s,)) for s in session_ids]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [])
        for sid in session_ids:
            self.assertTrue(monitor.is_alive(sid))


# ---------------------------------------------------------------------------
# SimpleAgent integration smoke
# ---------------------------------------------------------------------------

class TestSimpleAgentIntegration(unittest.TestCase):
    def setUp(self):
        import tempfile, os
        self._tmpdir = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    def _mem_db(self):
        return str(Path(self._tmpdir) / "mem.db")

    def test_agent_registers_session(self):
        from simple_agent import SimpleAgent
        agent = SimpleAgent(
            profile_dir=str(Path(__file__).resolve().parents[1] / "profiles" / "personal"),
            memory_db=self._mem_db(),
        )
        self.assertTrue(agent.heartbeat.is_alive(agent._session_id))

    def test_heartbeat_status_returns_dict(self):
        from simple_agent import SimpleAgent
        agent = SimpleAgent(
            profile_dir=str(Path(__file__).resolve().parents[1] / "profiles" / "personal"),
            memory_db=self._mem_db(),
        )
        status = agent.heartbeat_status()
        self.assertTrue(status["alive"])
        self.assertEqual(status["session_id"], agent._session_id)

    def test_run_pings_heartbeat(self):
        from simple_agent import SimpleAgent
        agent = SimpleAgent(
            profile_dir=str(Path(__file__).resolve().parents[1] / "profiles" / "personal"),
            memory_db=self._mem_db(),
        )
        before = agent.heartbeat.status(agent._session_id)["last_seen"]
        time.sleep(0.05)
        agent.run("Test heartbeat ping", capability="read")
        after = agent.heartbeat.status(agent._session_id)["last_seen"]
        self.assertGreaterEqual(after, before)


if __name__ == "__main__":
    unittest.main()
