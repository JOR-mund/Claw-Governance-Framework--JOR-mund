"""
core.runtime.heartbeat_runner
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Background daemon thread that auto-pings active sessions and evicts stale ones
at a configurable tick interval.

Usage::

    from core.runtime.heartbeat import HeartbeatMonitor
    from core.runtime.heartbeat_runner import BackgroundHeartbeatRunner

    monitor = HeartbeatMonitor(timeout_seconds=60)
    runner  = BackgroundHeartbeatRunner(monitor, tick_interval=15)

    runner.start()          # launches daemon thread

    # ... application runs ...

    runner.stop()           # graceful shutdown (waits up to tick_interval)

Context-manager interface::

    with BackgroundHeartbeatRunner(monitor, tick_interval=10) as runner:
        # thread is running
        ...
    # thread is stopped

Auto-ping
---------
If ``auto_ping_sessions`` is True (default), the runner calls
``monitor.ping(sid)`` for every *currently alive* session on each tick,
so sessions stay alive as long as the runner itself is alive.  Set to
False if you want the runner to only evict without refreshing.

On-tick callback
----------------
Supply ``on_tick`` to receive a summary dict after every tick::

    def my_hook(summary: dict) -> None:
        print(summary["evicted"], "sessions evicted")

    runner = BackgroundHeartbeatRunner(monitor, on_tick=my_hook)
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from .heartbeat import HeartbeatMonitor, SessionNotFoundError


# Type alias for the on-tick callback
TickCallback = Callable[[Dict[str, Any]], None]


class BackgroundHeartbeatRunner:
    """
    Daemon thread that periodically ticks a ``HeartbeatMonitor``.

    On each tick it:
      1. (Optionally) pings every currently alive session to keep them fresh.
      2. Calls ``monitor.evict_stale()`` — which in turn fires any registered
         on-stale callbacks and writes audit events.
      3. Calls the optional ``on_tick`` callback with a summary dict.

    Parameters
    ----------
    monitor : HeartbeatMonitor
        The monitor to operate on.
    tick_interval : float
        Seconds between ticks.  Default: 15.
    auto_ping_sessions : bool
        If True, ping every alive session each tick.  Default: True.
    on_tick : TickCallback, optional
        Called after each tick with a summary containing:
        ``tick_at``, ``evicted``, ``active``, ``auto_pinged``.
    """

    def __init__(
        self,
        monitor: HeartbeatMonitor,
        tick_interval: float = 15.0,
        auto_ping_sessions: bool = True,
        on_tick: Optional[TickCallback] = None,
    ) -> None:
        if tick_interval <= 0:
            raise ValueError("tick_interval must be positive")
        self._monitor = monitor
        self._tick_interval = tick_interval
        self._auto_ping = auto_ping_sessions
        self._on_tick = on_tick
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> "BackgroundHeartbeatRunner":
        """Start the background daemon thread.  Idempotent."""
        if self._thread is not None and self._thread.is_alive():
            return self
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop,
            name="cgf-heartbeat-runner",
            daemon=True,
        )
        self._thread.start()
        return self

    def stop(self, timeout: Optional[float] = None) -> None:
        """
        Signal the runner to stop and wait for the thread to finish.

        Parameters
        ----------
        timeout : float, optional
            Maximum seconds to wait.  Defaults to ``tick_interval + 1``.
        """
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout or self._tick_interval + 1)
            self._thread = None

    @property
    def running(self) -> bool:
        """True if the background thread is currently alive."""
        return self._thread is not None and self._thread.is_alive()

    # ------------------------------------------------------------------
    # Context-manager support
    # ------------------------------------------------------------------

    def __enter__(self) -> "BackgroundHeartbeatRunner":
        return self.start()

    def __exit__(self, *_: Any) -> None:
        self.stop()

    # ------------------------------------------------------------------
    # Internal loop
    # ------------------------------------------------------------------

    def _loop(self) -> None:
        while not self._stop_event.wait(timeout=self._tick_interval):
            self._tick()
        # One final tick on shutdown to drain any last stale sessions.
        self._tick()

    def _tick(self) -> None:
        tick_at = datetime.now(timezone.utc).isoformat()
        auto_pinged: List[str] = []

        # 1. Auto-ping alive sessions.
        if self._auto_ping:
            for snap in self._monitor.list_sessions():
                if snap.get("alive"):
                    sid = snap["session_id"]
                    try:
                        self._monitor.ping(sid)
                        auto_pinged.append(sid)
                    except SessionNotFoundError:
                        pass  # concurrently evicted — ignore

        # 2. Evict stale sessions (fires callbacks + audit internally).
        evicted = self._monitor.evict_stale()

        # 3. On-tick callback.
        if self._on_tick is not None:
            summary: Dict[str, Any] = {
                "tick_at": tick_at,
                "evicted": evicted,
                "auto_pinged": auto_pinged,
                "active": len(self._monitor.list_sessions()),
            }
            try:
                self._on_tick(summary)
            except Exception:
                pass  # never let the callback crash the runner
