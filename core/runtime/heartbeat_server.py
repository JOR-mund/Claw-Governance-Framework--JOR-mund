"""
core.runtime.heartbeat_server
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Lightweight HTTP server exposing ``/health`` and ``/metrics`` endpoints
for a ``HeartbeatMonitor``.  Uses only the Python standard library
(``http.server`` + ``threading``) — no external dependencies required.

Endpoints
---------
``GET /health``
    Returns JSON with overall health status, active session count, stale
    count, and an entry per session.

    Response 200 (all sessions alive)::

        {
          "status": "ok",
          "active_sessions": 3,
          "stale_sessions": 0,
          "sessions": [ {"session_id": "...", "alive": true, ...}, ... ]
        }

    Response 503 (one or more sessions are stale)::

        { "status": "degraded", "stale_sessions": 1, ... }

``GET /metrics``
    Returns Prometheus text exposition format (text/plain; version=0.0.4),
    compatible with Prometheus scraping and Pushgateway.

``GET /sessions``
    Returns JSON list of all session snapshots (active + stale).

``POST /evict``
    Evicts all stale sessions immediately and returns the list of evicted IDs.

Usage::

    from core.runtime.heartbeat import HeartbeatMonitor
    from core.runtime.heartbeat_server import HeartbeatServer

    monitor = HeartbeatMonitor(timeout_seconds=60)
    server  = HeartbeatServer(monitor, host="127.0.0.1", port=9101)

    server.start()          # daemon thread, non-blocking
    # ... scrape http://localhost:9101/metrics ...
    server.stop()

Context-manager::

    with HeartbeatServer(monitor, port=9101):
        ...                 # server runs while block executes
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from .heartbeat import HeartbeatMonitor
    from .heartbeat_metrics import HeartbeatMetricsExporter


class HeartbeatServer:
    """
    Embedded HTTP server for HeartbeatMonitor observability.

    Parameters
    ----------
    monitor : HeartbeatMonitor
        The monitor to expose.
    host : str
        Bind address.  Default: ``"127.0.0.1"``.
    port : int
        TCP port.  Default: ``9101``.
    labels : dict, optional
        Fixed Prometheus labels for the ``/metrics`` endpoint.
    """

    def __init__(
        self,
        monitor: "HeartbeatMonitor",
        host: str = "127.0.0.1",
        port: int = 9101,
        labels: Optional[Dict[str, str]] = None,
    ) -> None:
        from .heartbeat_metrics import HeartbeatMetricsExporter
        self._monitor = monitor
        self._host = host
        self._port = port
        self._exporter = HeartbeatMetricsExporter(monitor, labels=labels or {})
        self._httpd: Optional[HTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> "HeartbeatServer":
        """Start the HTTP server in a background daemon thread."""
        if self._thread is not None and self._thread.is_alive():
            return self
        handler_factory = _make_handler(self._monitor, self._exporter)
        self._httpd = HTTPServer((self._host, self._port), handler_factory)
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            name="cgf-heartbeat-server",
            daemon=True,
        )
        self._thread.start()
        return self

    def stop(self) -> None:
        """Shut down the HTTP server and wait for the thread to finish."""
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()  # release the underlying TCP socket
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def address(self) -> str:
        return f"http://{self._host}:{self._port}"

    # ------------------------------------------------------------------
    # Context-manager
    # ------------------------------------------------------------------

    def __enter__(self) -> "HeartbeatServer":
        return self.start()

    def __exit__(self, *_: Any) -> None:
        self.stop()

    def __repr__(self) -> str:  # pragma: no cover
        state = "running" if self.running else "stopped"
        return f"<HeartbeatServer {self.address} [{state}]>"


# ---------------------------------------------------------------------------
# Handler factory
# ---------------------------------------------------------------------------

def _make_handler(monitor: "HeartbeatMonitor", exporter: "HeartbeatMetricsExporter"):
    """Return a BaseHTTPRequestHandler class closed over monitor + exporter."""

    class _Handler(BaseHTTPRequestHandler):
        # Silence the default access log to avoid polluting stdout.
        def log_message(self, fmt: str, *args: Any) -> None:  # pragma: no cover
            pass

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?")[0].rstrip("/")
            if path == "/health":
                self._handle_health()
            elif path == "/metrics":
                self._handle_metrics()
            elif path == "/sessions":
                self._handle_sessions()
            else:
                self._send_json(404, {"error": f"unknown path: {path}"})

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?")[0].rstrip("/")
            if path == "/evict":
                self._handle_evict()
            else:
                self._send_json(404, {"error": f"unknown path: {path}"})

        # --------------------------------------------------------------

        def _handle_health(self) -> None:
            sessions = monitor.list_sessions()
            stale = [s for s in sessions if not s.get("alive", True)]
            status = "degraded" if stale else "ok"
            http_code = 503 if stale else 200
            body = {
                "status": status,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "active_sessions": len(sessions),
                "stale_sessions": len(stale),
                "sessions": sessions,
            }
            self._send_json(http_code, body)

        def _handle_metrics(self) -> None:
            text = exporter.to_prometheus_text()
            self._send(
                200,
                text.encode("utf-8"),
                content_type="text/plain; version=0.0.4; charset=utf-8",
            )

        def _handle_sessions(self) -> None:
            sessions = monitor.list_sessions()
            self._send_json(200, {"sessions": sessions, "count": len(sessions)})

        def _handle_evict(self) -> None:
            evicted = monitor.evict_stale()
            self._send_json(200, {"evicted": evicted, "count": len(evicted)})

        # --------------------------------------------------------------

        def _send_json(self, code: int, body: Dict[str, Any]) -> None:
            payload = json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8")
            self._send(code, payload, content_type="application/json; charset=utf-8")

        def _send(self, code: int, body: bytes, content_type: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return _Handler
