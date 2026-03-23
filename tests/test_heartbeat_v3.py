"""
tests/test_heartbeat_v3.py
~~~~~~~~~~~~~~~~~~~~~~~~~~

Tests for v0.4.0 heartbeat additions:
  - HeartbeatServer  (/health, /metrics, /sessions, POST /evict)
  - HeartbeatStore   (record, query, stats, purge, attach)
  - HeartbeatNamespaceRouter (multi-tenant isolation, global ops)
  - CLI              (status, list, evict, metrics, inspect, purge)
  - SimpleAgent      (heartbeat_db, heartbeat_server_port)

Converted from pytest to stdlib unittest (no external dependencies).
"""
from __future__ import annotations

import io
import json
import sys
import time
import unittest
import urllib.error
import urllib.request
import uuid
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.runtime.heartbeat import HeartbeatMonitor
from core.runtime.heartbeat_server import HeartbeatServer
from core.runtime.heartbeat_store import HeartbeatStore
from core.runtime.heartbeat_namespace import HeartbeatNamespaceRouter
from core.runtime.heartbeat_cli import main as cli_main, build_parser


def _sid() -> str:
    return str(uuid.uuid4())

def _fresh_monitor(timeout: int = 60) -> HeartbeatMonitor:
    return HeartbeatMonitor(timeout_seconds=timeout)

def _free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ===========================================================================
# HeartbeatServer
# ===========================================================================

class TestHeartbeatServer(unittest.TestCase):
    def _get(self, port: int, path: str) -> tuple[dict, int]:
        url = f"http://127.0.0.1:{port}{path}"
        with urllib.request.urlopen(url, timeout=3) as r:
            return json.loads(r.read()), r.status

    def _post(self, port: int, path: str) -> tuple[dict, int]:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}", method="POST", data=b""
        )
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.loads(r.read()), r.status

    def _start_server(self, monitor=None, port=None):
        monitor = monitor or _fresh_monitor()
        port = port or _free_port()
        sid = _sid()
        monitor.register(sid)
        server = HeartbeatServer(monitor, port=port)
        server.start()
        time.sleep(0.05)
        return server, monitor, sid, port

    def test_server_starts_and_stops(self):
        server, *_ = self._start_server()
        self.assertTrue(server.running)
        server.stop()
        self.assertFalse(server.running)

    def test_context_manager(self):
        monitor = _fresh_monitor()
        port = _free_port()
        with HeartbeatServer(monitor, port=port) as srv:
            self.assertTrue(srv.running)
        self.assertFalse(srv.running)

    def test_health_endpoint_ok(self):
        server, monitor, sid, port = self._start_server()
        try:
            data, code = self._get(port, "/health")
            self.assertEqual(code, 200)
            self.assertEqual(data["status"], "ok")
            self.assertGreaterEqual(data["active_sessions"], 1)
        finally:
            server.stop()

    def test_health_endpoint_degraded_when_stale(self):
        monitor = HeartbeatMonitor(timeout_seconds=1)
        sid = _sid()
        monitor.register(sid)
        port = _free_port()
        with HeartbeatServer(monitor, port=port):
            time.sleep(0.05)
            time.sleep(1.1)
            try:
                req = urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/health", timeout=3
                )
                data = json.loads(req.read())
                code = req.status
            except urllib.error.HTTPError as exc:
                data = json.loads(exc.read())
                code = exc.code
        self.assertEqual(code, 503)
        self.assertEqual(data["status"], "degraded")

    def test_metrics_endpoint(self):
        server, monitor, sid, port = self._start_server()
        try:
            url = f"http://127.0.0.1:{port}/metrics"
            with urllib.request.urlopen(url, timeout=3) as r:
                text = r.read().decode()
            self.assertIn("cgf_heartbeat_", text)
            self.assertIn("# HELP", text)
        finally:
            server.stop()

    def test_sessions_endpoint(self):
        server, monitor, sid, port = self._start_server()
        try:
            data, code = self._get(port, "/sessions")
            self.assertEqual(code, 200)
            self.assertIn("sessions", data)
            ids = [s["session_id"] for s in data["sessions"]]
            self.assertIn(sid, ids)
        finally:
            server.stop()

    def test_evict_endpoint(self):
        monitor = HeartbeatMonitor(timeout_seconds=1)
        sid = _sid()
        monitor.register(sid)
        port = _free_port()
        with HeartbeatServer(monitor, port=port):
            time.sleep(0.05)
            time.sleep(1.1)
            data, code = self._post(port, "/evict")
        self.assertEqual(code, 200)
        self.assertIn(sid, data.get("evicted", []))

    def test_unknown_path_returns_404(self):
        server, *_, port = self._start_server()
        try:
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/nope", timeout=3)
            self.assertEqual(ctx.exception.code, 404)
        finally:
            server.stop()

    def test_address_property(self):
        server, *_, port = self._start_server()
        try:
            self.assertIn(f":{port}", server.address)
        finally:
            server.stop()


# ===========================================================================
# HeartbeatStore
# ===========================================================================

class TestHeartbeatStore(unittest.TestCase):
    def setUp(self):
        self.store = HeartbeatStore(":memory:")

    def test_record_and_retrieve_session(self):
        sid = _sid()
        self.store.record_session(sid, namespace="prod")
        history = self.store.session_history(namespace="prod")
        ids = [r["session_id"] for r in history]
        self.assertIn(sid, ids)

    def test_record_ping(self):
        sid = _sid()
        self.store.record_session(sid)
        ping_id = self.store.record_ping(sid, age_seconds=0.5)
        self.assertTrue(ping_id)
        pings = self.store.get_pings(session_id=sid)
        self.assertEqual(len(pings), 1)
        self.assertAlmostEqual(pings[0]["age_seconds"], 0.5, places=3)

    def test_ping_count(self):
        sid = _sid()
        self.store.record_session(sid)
        for _ in range(5):
            self.store.record_ping(sid)
        self.assertEqual(self.store.ping_count(sid), 5)
        self.assertEqual(self.store.ping_count(), 5)

    def test_record_eviction(self):
        sid = _sid()
        self.store.record_session(sid)
        self.store.record_eviction(sid, reason="stale")
        history = self.store.session_history(include_evicted=True)
        match = next(r for r in history if r["session_id"] == sid)
        self.assertEqual(match["eviction_reason"], "stale")
        self.assertIsNotNone(match["evicted_at"])

    def test_session_stats(self):
        sid = _sid()
        self.store.record_session(sid)
        for age in [0.1, 0.2, 0.3]:
            self.store.record_ping(sid, age_seconds=age)
        stats = self.store.session_stats(sid)
        self.assertEqual(stats["ping_count"], 3)
        self.assertAlmostEqual(stats["avg_age_seconds"], 0.2, places=3)
        self.assertAlmostEqual(stats["max_age_seconds"], 0.3, places=3)

    def test_session_stats_unknown(self):
        self.assertEqual(self.store.session_stats("nonexistent"), {})

    def test_namespace_filter(self):
        sid_a, sid_b = _sid(), _sid()
        self.store.record_session(sid_a, namespace="prod")
        self.store.record_session(sid_b, namespace="stage")
        prod = self.store.session_history(namespace="prod")
        self.assertTrue(all(r["namespace"] == "prod" for r in prod))

    def test_get_pings_since_filter(self):
        sid = _sid()
        self.store.record_session(sid)
        past = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
        self.store.record_ping(sid, pinged_at=past)
        future_ref = datetime.now(timezone.utc).isoformat()
        self.store.record_ping(sid)
        pings = self.store.get_pings(session_id=sid, since=future_ref)
        self.assertEqual(len(pings), 1)

    def test_purge_pings(self):
        sid = _sid()
        self.store.record_session(sid)
        old = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
        self.store.record_ping(sid, pinged_at=old)
        self.store.record_ping(sid)
        cutoff = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        deleted = self.store.purge_pings(before=cutoff)
        self.assertEqual(deleted, 1)
        self.assertEqual(self.store.ping_count(sid), 1)

    def test_attach_to_monitor(self):
        store = HeartbeatStore(":memory:")
        monitor = _fresh_monitor()
        store.attach(monitor, namespace="test")
        sid = _sid()
        monitor.register(sid)
        monitor.ping(sid)
        monitor.ping(sid)
        self.assertEqual(store.ping_count(sid), 2)
        history = store.session_history(namespace="test")
        ids = [r["session_id"] for r in history]
        self.assertIn(sid, ids)

    def test_attach_records_eviction(self):
        store = HeartbeatStore(":memory:")
        monitor = HeartbeatMonitor(timeout_seconds=1)
        store.attach(monitor, namespace="evict-test")
        sid = _sid()
        monitor.register(sid)
        time.sleep(1.1)
        monitor.evict_stale()
        history = store.session_history(namespace="evict-test", include_evicted=True)
        match = next((r for r in history if r["session_id"] == sid), None)
        self.assertIsNotNone(match)
        self.assertEqual(match["eviction_reason"], "stale")

    def test_re_register_clears_eviction(self):
        sid = _sid()
        self.store.record_session(sid)
        self.store.record_eviction(sid, reason="stale")
        self.store.record_session(sid)
        history = self.store.session_history(include_evicted=True)
        match = next(r for r in history if r["session_id"] == sid)
        self.assertIsNone(match["evicted_at"])


# ===========================================================================
# HeartbeatNamespaceRouter
# ===========================================================================

class TestNamespaceRouter(unittest.TestCase):
    def setUp(self):
        self.router = HeartbeatNamespaceRouter(default_timeout=60)

    def test_namespace_creates_monitor(self):
        m = self.router.namespace("prod")
        self.assertIsInstance(m, HeartbeatMonitor)

    def test_same_namespace_returns_same_monitor(self):
        m1 = self.router.namespace("prod")
        m2 = self.router.namespace("prod")
        self.assertIs(m1, m2)

    def test_isolation_between_namespaces(self):
        prod  = self.router.namespace("prod")
        stage = self.router.namespace("stage")
        sid = _sid()
        prod.register(sid)
        self.assertTrue(prod.is_alive(sid))
        self.assertFalse(stage.is_alive(sid))

    def test_custom_timeout_per_namespace(self):
        m = self.router.namespace("fast", timeout_seconds=5)
        self.assertEqual(m.timeout_seconds, 5)

    def test_list_namespaces(self):
        self.router.namespace("prod")
        self.router.namespace("stage")
        self.router.namespace("dev")
        ns = self.router.list_namespaces()
        self.assertEqual(set(ns), {"prod", "stage", "dev"})

    def test_drop_namespace(self):
        self.router.namespace("tmp")
        self.assertTrue(self.router.drop_namespace("tmp"))
        self.assertNotIn("tmp", self.router.list_namespaces())
        self.assertFalse(self.router.drop_namespace("tmp"))

    def test_namespace_info(self):
        m = self.router.namespace("prod")
        sid = _sid()
        m.register(sid)
        info = self.router.namespace_info("prod")
        self.assertEqual(info["namespace"], "prod")
        self.assertEqual(info["active_sessions"], 1)

    def test_namespace_info_unknown_raises(self):
        with self.assertRaises(KeyError):
            self.router.namespace_info("nonexistent")

    def test_global_metrics_aggregates(self):
        for ns in ("a", "b", "c"):
            m = self.router.namespace(ns)
            sid = _sid()
            m.register(sid)
            m.ping(sid)
        gm = self.router.global_metrics()
        self.assertEqual(gm["pings"], 3)
        self.assertEqual(gm["active_sessions"], 3)
        self.assertEqual(gm["namespace_count"], 3)
        self.assertEqual(set(gm["namespaces"].keys()), {"a", "b", "c"})

    def test_evict_all_stale(self):
        router = HeartbeatNamespaceRouter(default_timeout=1)
        for ns in ("x", "y"):
            m = router.namespace(ns)
            m.register(_sid())
        time.sleep(1.1)
        result = router.evict_all_stale()
        self.assertIn("x", result)
        self.assertIn("y", result)

    def test_list_all_sessions(self):
        sid1, sid2 = _sid(), _sid()
        self.router.namespace("a").register(sid1)
        self.router.namespace("b").register(sid2)
        all_sessions = self.router.list_all_sessions()
        self.assertIn(sid1, [s["session_id"] for s in all_sessions.get("a", [])])
        self.assertIn(sid2, [s["session_id"] for s in all_sessions.get("b", [])])

    def test_register_and_ping_convenience(self):
        sid = _sid()
        self.router.register("prod", sid)
        snap = self.router.ping("prod", sid)
        self.assertEqual(snap["session_id"], sid)

    def test_ping_unknown_namespace_raises(self):
        with self.assertRaises(KeyError):
            self.router.ping("ghost", _sid())

    def test_is_alive_cross_namespace(self):
        sid = _sid()
        self.router.register("prod", sid)
        self.assertTrue(self.router.is_alive("prod", sid))
        self.assertFalse(self.router.is_alive("stage", sid))

    def test_add_stale_callback_all(self):
        router = HeartbeatNamespaceRouter(default_timeout=1)
        fired = []
        router.namespace("a")
        router.namespace("b")
        router.add_stale_callback_all(lambda sid, snap: fired.append(sid))
        router.namespace("a").register(_sid())
        router.namespace("b").register(_sid())
        time.sleep(1.1)
        router.evict_all_stale()
        self.assertEqual(len(fired), 2)


# ===========================================================================
# CLI
# ===========================================================================

class TestCLI(unittest.TestCase):
    def _run(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            try:
                code = cli_main(argv)
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
        return code, buf.getvalue()

    def setUp(self):
        import tempfile
        self._tmpdir = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    def _db(self, name="hb.db"):
        return str(Path(self._tmpdir) / name)

    def test_help_exits_zero(self):
        with self.assertRaises(SystemExit) as ctx:
            cli_main(["--help"])
        self.assertEqual(ctx.exception.code, 0)

    def test_status_no_db_returns_nonzero(self):
        code, _ = self._run(["--db", str(Path(self._tmpdir) / "no.db"), "status"])
        self.assertNotEqual(code, 0)

    def test_list_json_format(self):
        db = self._db()
        store = HeartbeatStore(db)
        sid = _sid()
        store.record_session(sid, namespace="test")
        code, out = self._run(["--db", db, "--format", "json", "list"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertTrue(any(r["session_id"] == sid for r in data))

    def test_inspect_found(self):
        db = self._db()
        store = HeartbeatStore(db)
        sid = _sid()
        store.record_session(sid)
        store.record_ping(sid, age_seconds=1.23)
        code, out = self._run(["--db", db, "inspect", sid])
        self.assertEqual(code, 0)
        self.assertIn(sid, out)

    def test_inspect_not_found(self):
        db = self._db()
        HeartbeatStore(db)
        code, _ = self._run(["--db", db, "inspect", "nonexistent"])
        self.assertNotEqual(code, 0)

    def test_purge_command(self):
        db = self._db()
        store = HeartbeatStore(db)
        sid = _sid()
        store.record_session(sid)
        old_ts = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        store.record_ping(sid, pinged_at=old_ts)
        store.record_ping(sid)
        cutoff = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        code, out = self._run(["--db", db, "purge", "--before", cutoff])
        self.assertEqual(code, 0)
        self.assertIn("1", out)

    def test_metrics_no_url(self):
        db = self._db()
        HeartbeatStore(db)
        code, out = self._run(["--db", db, "metrics"])
        self.assertEqual(code, 0)
        self.assertIn("cgf_heartbeat_", out)

    def test_evict_without_url_returns_error(self):
        code, _ = self._run(["--db", str(Path(self._tmpdir) / "x.db"), "evict"])
        self.assertNotEqual(code, 0)

    def test_status_http_mode(self):
        monitor = _fresh_monitor()
        sid = _sid()
        monitor.register(sid)
        port = _free_port()
        with HeartbeatServer(monitor, port=port):
            time.sleep(0.05)
            code, out = self._run([f"--url=http://127.0.0.1:{port}", "status"])
        self.assertEqual(code, 0)

    def test_evict_http_mode(self):
        monitor = HeartbeatMonitor(timeout_seconds=1)
        sid = _sid()
        monitor.register(sid)
        port = _free_port()
        with HeartbeatServer(monitor, port=port):
            time.sleep(0.05)
            time.sleep(1.1)
            code, out = self._run([f"--url=http://127.0.0.1:{port}", "evict"])
        self.assertEqual(code, 0)
        self.assertTrue(sid in out or "Evicted" in out)

    def test_metrics_http_mode(self):
        monitor = _fresh_monitor()
        monitor.register(_sid())
        port = _free_port()
        with HeartbeatServer(monitor, port=port):
            time.sleep(0.05)
            code, out = self._run([f"--url=http://127.0.0.1:{port}", "metrics"])
        self.assertEqual(code, 0)
        self.assertIn("cgf_heartbeat_", out)


# ===========================================================================
# SimpleAgent integration
# ===========================================================================

class TestSimpleAgentV3(unittest.TestCase):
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
            heartbeat_db=str(Path(self._tmpdir) / "hb.db"),
            **kwargs,
        )

    def test_heartbeat_store_attached(self):
        agent = self._agent()
        self.assertIsNotNone(agent.heartbeat_store)
        agent.run("read test", capability="read")
        count = agent.heartbeat_store.ping_count(agent._session_id)
        self.assertGreaterEqual(count, 1)

    def test_heartbeat_server_starts(self):
        port = _free_port()
        agent = self._agent(heartbeat_server_port=port)
        self.assertIsNotNone(agent._server)
        self.assertTrue(agent._server.running)
        agent.shutdown()

    def test_shutdown_stops_server(self):
        port = _free_port()
        agent = self._agent(heartbeat_server_port=port)
        agent.shutdown()
        self.assertIsNone(agent._server)

    def test_session_recorded_in_store(self):
        agent = self._agent()
        history = agent.heartbeat_store.session_history(namespace=agent.namespace)
        ids = [r["session_id"] for r in history]
        self.assertIn(agent._session_id, ids)


if __name__ == "__main__":
    unittest.main()
