"""
tests/test_heartbeat_v2.py
~~~~~~~~~~~~~~~~~~~~~~~~~~

Tests for the v0.3.0 heartbeat additions:
  - HeartbeatMonitor: callbacks, audit, metrics()
  - BackgroundHeartbeatRunner: lifecycle, auto-ping, on-tick, eviction
  - HeartbeatMetricsExporter: dict, Prometheus text, counter registry flush
  - SimpleAgent: new params, shutdown(), metrics(), prometheus_metrics()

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
    _write_audit,
)
from core.runtime.heartbeat_runner import BackgroundHeartbeatRunner
from core.runtime.heartbeat_metrics import HeartbeatMetricsExporter, _render_labels
from core.metrics import CounterRegistry


# ---------------------------------------------------------------------------
# Helpers / fakes
# ---------------------------------------------------------------------------

class _FakeAuditStore:
    """In-memory audit store for testing."""
    def __init__(self):
        self.events: list[dict] = []
        self._lock = threading.Lock()

    def write(self, event: dict) -> None:
        with self._lock:
            self.events.append(event)

    def event_types(self) -> list[str]:
        with self._lock:
            return [e["event_type"] for e in self.events]


def _fresh_monitor(**kwargs) -> HeartbeatMonitor:
    return HeartbeatMonitor(timeout_seconds=60, **kwargs)

def _sid() -> str:
    return str(uuid.uuid4())


# ===========================================================================
# HeartbeatMonitor — callbacks
# ===========================================================================

class TestCallbacks(unittest.TestCase):
    def test_add_and_fire_callback_on_evict_stale(self):
        fired: list[tuple] = []
        monitor = HeartbeatMonitor(timeout_seconds=1)
        sid = _sid()
        monitor.register(sid)
        monitor.add_stale_callback(lambda s, snap: fired.append((s, snap)))
        time.sleep(1.1)
        evicted = monitor.evict_stale()
        self.assertIn(sid, evicted)
        self.assertEqual(len(fired), 1)
        self.assertEqual(fired[0][0], sid)
        self.assertIn("last_seen", fired[0][1])

    def test_multiple_callbacks_all_fired(self):
        results: list[int] = []
        monitor = HeartbeatMonitor(timeout_seconds=1)
        sid = _sid()
        monitor.register(sid)
        for i in range(3):
            monitor.add_stale_callback(lambda s, snap, i=i: results.append(i))
        time.sleep(1.1)
        monitor.evict_stale()
        self.assertEqual(sorted(results), [0, 1, 2])

    def test_crashing_callback_does_not_abort_eviction(self):
        monitor = HeartbeatMonitor(timeout_seconds=1)
        sid1, sid2 = _sid(), _sid()
        monitor.register(sid1)
        monitor.register(sid2)
        fired_second = []
        monitor.add_stale_callback(lambda s, snap: (_ for _ in ()).throw(RuntimeError("boom")))
        monitor.add_stale_callback(lambda s, snap: fired_second.append(s))
        time.sleep(1.1)
        evicted = monitor.evict_stale()
        self.assertEqual(set(evicted), {sid1, sid2})
        self.assertEqual(len(fired_second), 2)

    def test_remove_callback(self):
        fired = []
        cb = lambda s, snap: fired.append(s)
        monitor = HeartbeatMonitor(timeout_seconds=1)
        monitor.add_stale_callback(cb)
        self.assertTrue(monitor.remove_stale_callback(cb))
        self.assertFalse(monitor.remove_stale_callback(cb))
        sid = _sid()
        monitor.register(sid)
        time.sleep(1.1)
        monitor.evict_stale()
        self.assertEqual(fired, [])

    def test_callback_receives_correct_snapshot_keys(self):
        snaps = []
        monitor = HeartbeatMonitor(timeout_seconds=1)
        sid = _sid()
        monitor.register(sid)
        monitor.add_stale_callback(lambda s, snap: snaps.append(snap))
        time.sleep(1.1)
        monitor.evict_stale()
        self.assertTrue(snaps)
        snap = snaps[0]
        for key in ("session_id", "registered_at", "last_seen", "age_seconds"):
            self.assertIn(key, snap, f"missing key: {key}")


# ===========================================================================
# HeartbeatMonitor — audit integration
# ===========================================================================

class TestAuditIntegration(unittest.TestCase):
    def test_ping_writes_audit_event(self):
        store = _FakeAuditStore()
        monitor = HeartbeatMonitor(timeout_seconds=60, audit_store=store)
        sid = _sid()
        monitor.register(sid)
        monitor.ping(sid)
        self.assertIn("heartbeat.ping", store.event_types())

    def test_evict_stale_writes_evict_event(self):
        store = _FakeAuditStore()
        monitor = HeartbeatMonitor(timeout_seconds=1, audit_store=store)
        sid = _sid()
        monitor.register(sid)
        time.sleep(1.1)
        monitor.evict_stale()
        self.assertIn("heartbeat.evict", store.event_types())

    def test_audit_event_has_required_fields(self):
        store = _FakeAuditStore()
        monitor = HeartbeatMonitor(timeout_seconds=60, audit_store=store)
        sid = _sid()
        monitor.register(sid)
        monitor.ping(sid)
        event = next(e for e in store.events if e["event_type"] == "heartbeat.ping")
        for key in ("event_id", "event_type", "actor", "timestamp", "session_id", "payload"):
            self.assertIn(key, event, f"missing audit field: {key}")

    def test_audit_store_error_does_not_crash_ping(self):
        class _BadStore:
            def write(self, event):
                raise OSError("disk full")
        monitor = HeartbeatMonitor(timeout_seconds=60, audit_store=_BadStore())
        sid = _sid()
        monitor.register(sid)
        monitor.ping(sid)  # must not raise

    def test_no_audit_without_store(self):
        monitor = _fresh_monitor()
        sid = _sid()
        monitor.register(sid)
        monitor.ping(sid)

    def test_multiple_pings_write_multiple_audit_events(self):
        store = _FakeAuditStore()
        monitor = HeartbeatMonitor(timeout_seconds=60, audit_store=store)
        sid = _sid()
        monitor.register(sid)
        for _ in range(5):
            monitor.ping(sid)
        ping_events = [e for e in store.events if e["event_type"] == "heartbeat.ping"]
        self.assertEqual(len(ping_events), 5)


# ===========================================================================
# HeartbeatMonitor — metrics()
# ===========================================================================

class TestMetrics(unittest.TestCase):
    def test_initial_metrics_zeroed(self):
        m = _fresh_monitor()
        snap = m.metrics()
        self.assertEqual(snap["pings"], 0)
        self.assertEqual(snap["evictions"], 0)
        self.assertEqual(snap["stale_fires"], 0)
        self.assertEqual(snap["registrations"], 0)
        self.assertEqual(snap["active_sessions"], 0)
        self.assertEqual(snap["stale_sessions"], 0)

    def test_ping_increments_counter(self):
        m = _fresh_monitor()
        sid = _sid()
        m.register(sid)
        m.ping(sid)
        m.ping(sid)
        self.assertEqual(m.metrics()["pings"], 2)

    def test_registration_increments_counter(self):
        m = _fresh_monitor()
        m.register(_sid())
        m.register(_sid())
        self.assertEqual(m.metrics()["registrations"], 2)

    def test_re_register_does_not_double_count(self):
        m = _fresh_monitor()
        sid = _sid()
        m.register(sid)
        m.register(sid)
        self.assertEqual(m.metrics()["registrations"], 1)

    def test_eviction_increments_counter(self):
        m = HeartbeatMonitor(timeout_seconds=1)
        sid = _sid()
        m.register(sid)
        time.sleep(1.1)
        m.evict_stale()
        self.assertEqual(m.metrics()["evictions"], 1)

    def test_active_sessions_gauge(self):
        m = _fresh_monitor()
        ids = [_sid() for _ in range(4)]
        for s in ids:
            m.register(s)
        self.assertEqual(m.metrics()["active_sessions"], 4)
        m.evict(ids[0])
        self.assertEqual(m.metrics()["active_sessions"], 3)

    def test_stale_sessions_gauge(self):
        m = HeartbeatMonitor(timeout_seconds=1)
        sid = _sid()
        m.register(sid)
        self.assertEqual(m.metrics()["stale_sessions"], 0)
        time.sleep(1.1)
        self.assertEqual(m.metrics()["stale_sessions"], 1)

    def test_stale_fires_increments_per_callback_per_session(self):
        fired = []
        m = HeartbeatMonitor(timeout_seconds=1)
        m.add_stale_callback(lambda s, snap: fired.append(s))
        m.add_stale_callback(lambda s, snap: None)
        for _ in range(2):
            m.register(_sid())
        time.sleep(1.1)
        m.evict_stale()
        self.assertEqual(m.metrics()["stale_fires"], 4)


# ===========================================================================
# BackgroundHeartbeatRunner
# ===========================================================================

class TestBackgroundRunner(unittest.TestCase):
    def test_start_and_stop(self):
        monitor = _fresh_monitor()
        runner = BackgroundHeartbeatRunner(monitor, tick_interval=0.1)
        self.assertFalse(runner.running)
        runner.start()
        self.assertTrue(runner.running)
        runner.stop()
        self.assertFalse(runner.running)

    def test_context_manager(self):
        monitor = _fresh_monitor()
        with BackgroundHeartbeatRunner(monitor, tick_interval=0.1) as runner:
            self.assertTrue(runner.running)
        self.assertFalse(runner.running)

    def test_idempotent_start(self):
        monitor = _fresh_monitor()
        runner = BackgroundHeartbeatRunner(monitor, tick_interval=0.1)
        runner.start()
        runner.start()
        self.assertTrue(runner.running)
        runner.stop()

    def test_evicts_stale_sessions(self):
        monitor = HeartbeatMonitor(timeout_seconds=1)
        sid = _sid()
        monitor.register(sid)
        runner = BackgroundHeartbeatRunner(
            monitor, tick_interval=0.3, auto_ping_sessions=False
        )
        runner.start()
        time.sleep(1.5)
        runner.stop()
        self.assertFalse(monitor.is_alive(sid))

    def test_auto_ping_keeps_session_alive(self):
        monitor = HeartbeatMonitor(timeout_seconds=1)
        sid = _sid()
        monitor.register(sid)
        runner = BackgroundHeartbeatRunner(
            monitor, tick_interval=0.3, auto_ping_sessions=True
        )
        runner.start()
        time.sleep(1.5)
        runner.stop()
        self.assertTrue(monitor.is_alive(sid))

    def test_on_tick_callback_receives_summary(self):
        summaries = []
        monitor = _fresh_monitor()
        sid = _sid()
        monitor.register(sid)
        runner = BackgroundHeartbeatRunner(
            monitor,
            tick_interval=0.1,
            on_tick=lambda s: summaries.append(s),
        )
        runner.start()
        time.sleep(0.4)
        runner.stop()
        self.assertGreaterEqual(len(summaries), 1)
        first = summaries[0]
        for key in ("tick_at", "evicted", "active", "auto_pinged"):
            self.assertIn(key, first, f"missing key in tick summary: {key}")

    def test_crashing_on_tick_does_not_kill_runner(self):
        def bad_tick(s):
            raise RuntimeError("tick exploded")
        monitor = _fresh_monitor()
        monitor.register(_sid())
        runner = BackgroundHeartbeatRunner(
            monitor, tick_interval=0.1, on_tick=bad_tick
        )
        runner.start()
        time.sleep(0.4)
        self.assertTrue(runner.running)
        runner.stop()

    def test_invalid_tick_interval_raises(self):
        monitor = _fresh_monitor()
        with self.assertRaises(ValueError):
            BackgroundHeartbeatRunner(monitor, tick_interval=0)

    def test_runner_fires_stale_callbacks(self):
        fired: list[str] = []
        monitor = HeartbeatMonitor(timeout_seconds=1)
        monitor.add_stale_callback(lambda sid, snap: fired.append(sid))
        sid = _sid()
        monitor.register(sid)
        runner = BackgroundHeartbeatRunner(
            monitor, tick_interval=0.3, auto_ping_sessions=False
        )
        runner.start()
        time.sleep(1.5)
        runner.stop()
        self.assertIn(sid, fired)

    def test_runner_increments_ping_metrics_when_auto_ping(self):
        monitor = _fresh_monitor()
        sid = _sid()
        monitor.register(sid)
        runner = BackgroundHeartbeatRunner(
            monitor, tick_interval=0.1, auto_ping_sessions=True
        )
        runner.start()
        time.sleep(0.4)
        runner.stop()
        self.assertGreater(monitor.metrics()["pings"], 0)


# ===========================================================================
# HeartbeatMetricsExporter
# ===========================================================================

class TestMetricsExporter(unittest.TestCase):
    def _monitor_with_activity(self) -> HeartbeatMonitor:
        m = _fresh_monitor()
        sid = _sid()
        m.register(sid)
        m.ping(sid)
        m.ping(sid)
        return m

    def test_to_dict_has_required_keys(self):
        m = self._monitor_with_activity()
        exp = HeartbeatMetricsExporter(m)
        d = exp.to_dict()
        self.assertIn("scraped_at", d)
        self.assertIn("metrics", d)
        self.assertIn("prefix", d)

    def test_to_dict_contains_pings(self):
        m = self._monitor_with_activity()
        exp = HeartbeatMetricsExporter(m)
        d = exp.to_dict()
        key = "cgf_heartbeat_pings_total"
        self.assertIn(key, d["metrics"])
        self.assertEqual(d["metrics"][key], 2)

    def test_prometheus_text_format(self):
        m = self._monitor_with_activity()
        exp = HeartbeatMetricsExporter(m, labels={"env": "test"})
        text = exp.to_prometheus_text()
        self.assertIn("# HELP", text)
        self.assertIn("# TYPE", text)
        self.assertIn('env="test"', text)
        self.assertTrue(text.endswith("\n"))

    def test_prometheus_text_contains_all_metrics(self):
        m = self._monitor_with_activity()
        exp = HeartbeatMetricsExporter(m)
        text = exp.to_prometheus_text()
        for suffix in (
            "pings_total",
            "evictions_total",
            "stale_fires_total",
            "registrations_total",
            "active_sessions",
            "stale_sessions",
            "timeout_seconds",
        ):
            self.assertIn(f"cgf_heartbeat_{suffix}", text, f"missing metric: {suffix}")

    def test_custom_prefix(self):
        m = _fresh_monitor()
        m.register(_sid())
        exp = HeartbeatMetricsExporter(m, prefix="myapp_hb")
        text = exp.to_prometheus_text()
        self.assertIn("myapp_hb_", text)

    def test_flush_into_counter_registry(self):
        m = self._monitor_with_activity()
        exp = HeartbeatMetricsExporter(m)
        cr = CounterRegistry()
        exp.flush_into_counter_registry(cr)
        snap = cr.snapshot()
        self.assertEqual(snap.get("cgf_heartbeat_pings_total", 0), 2)

    def test_flush_skips_gauge_metrics(self):
        m = _fresh_monitor()
        m.register(_sid())
        exp = HeartbeatMetricsExporter(m)
        cr = CounterRegistry()
        exp.flush_into_counter_registry(cr)
        snap = cr.snapshot()
        for gauge in (
            "cgf_heartbeat_active_sessions",
            "cgf_heartbeat_stale_sessions",
            "cgf_heartbeat_timeout_seconds",
        ):
            self.assertNotIn(gauge, snap)

    def test_render_labels_empty(self):
        self.assertEqual(_render_labels({}), "")

    def test_render_labels_single(self):
        self.assertEqual(_render_labels({"env": "prod"}), '{env="prod"}')

    def test_render_labels_multiple_sorted(self):
        result = _render_labels({"z": "1", "a": "2"})
        self.assertEqual(result, '{a="2",z="1"}')


# ===========================================================================
# SimpleAgent integration
# ===========================================================================

class TestSimpleAgentV2(unittest.TestCase):
    def setUp(self):
        import tempfile
        self._tmpdir = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    def _agent(self, **kwargs):
        from simple_agent import SimpleAgent
        profile = Path(__file__).resolve().parents[1] / "profiles" / "personal"
        return SimpleAgent(
            profile_dir=str(profile),
            memory_db=str(Path(self._tmpdir) / "mem.db"),
            **kwargs,
        )

    def test_default_construction(self):
        agent = self._agent()
        self.assertTrue(agent.heartbeat.is_alive(agent._session_id))
        self.assertIsNone(agent._runner)

    def test_auto_heartbeat_starts_runner(self):
        agent = self._agent(auto_heartbeat=True, heartbeat_tick=0.1)
        self.assertIsNotNone(agent._runner)
        self.assertTrue(agent._runner.running)
        agent.shutdown()

    def test_shutdown_stops_runner(self):
        agent = self._agent(auto_heartbeat=True, heartbeat_tick=0.1)
        agent.shutdown()
        self.assertIsNone(agent._runner)
        self.assertFalse(agent.heartbeat.is_alive(agent._session_id))

    def test_metrics_returns_dict(self):
        agent = self._agent()
        d = agent.metrics()
        self.assertIn("metrics", d)
        self.assertIn("scraped_at", d)

    def test_prometheus_metrics_returns_text(self):
        agent = self._agent()
        text = agent.prometheus_metrics()
        self.assertIn("# HELP", text)
        self.assertIn("cgf_heartbeat_", text)

    def test_run_increments_ping_counter(self):
        agent = self._agent()
        before = agent.heartbeat.metrics()["pings"]
        agent.run("test action", capability="read")
        after = agent.heartbeat.metrics()["pings"]
        self.assertGreater(after, before)

    def test_heartbeat_status_after_run(self):
        agent = self._agent()
        agent.run("test action", capability="read")
        status = agent.heartbeat_status()
        self.assertTrue(status["alive"])
        self.assertIn("age_seconds", status)

    def test_custom_heartbeat_timeout(self):
        agent = self._agent(heartbeat_timeout=999)
        self.assertEqual(agent.heartbeat.timeout_seconds, 999)


if __name__ == "__main__":
    unittest.main()
