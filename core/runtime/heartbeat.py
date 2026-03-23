"""
core.runtime.heartbeat
~~~~~~~~~~~~~~~~~~~~~~

Heartbeat monitor for CGF sessions and capability leases.

A HeartbeatMonitor tracks the last-seen timestamp for every active session.
Callers ``ping()`` the monitor each time an agent performs work; the monitor
marks sessions as *stale* once they go quiet for longer than ``timeout_seconds``.

New in v0.3.0
-------------
* **On-stale callbacks** — register callables that fire the moment a session is
  detected as stale (fired by ``evict_stale()`` and by ``BackgroundHeartbeatRunner``).
* **Audit integration** — supply an ``audit_store`` (anything with a ``.write()``
  method) and every ping + eviction is persisted as a structured audit event.
* **Built-in metrics** — ``HeartbeatMonitor.metrics()`` returns live counters for
  pings, evictions, stale-fires, and active session count.  Feed these into
  ``HeartbeatMetricsExporter`` for Prometheus text output.

Usage::

    from core.runtime.heartbeat import HeartbeatMonitor

    monitor = HeartbeatMonitor(timeout_seconds=60)
    monitor.add_stale_callback(lambda sid, snap: print(f"stale: {sid}"))
    monitor.register(session_id)

    # inside your agent loop:
    monitor.ping(session_id)

    # check health:
    if not monitor.is_alive(session_id):
        monitor.evict(session_id)

    # bulk cleanup (fires callbacks for each stale session):
    evicted = monitor.evict_stale()

Integration with leases
-----------------------
When ``track_leases=True`` (default) and a lease dict is supplied to
``ping()``, the monitor also checks whether the lease has expired and
raises ``LeaseExpiredError`` so the caller can re-issue it.
"""
from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Protocol, runtime_checkable


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class SessionNotFoundError(KeyError):
    """Raised when an operation targets a session that has not been registered."""


class LeaseExpiredError(RuntimeError):
    """Raised when the lease supplied to ping() has already expired."""


# ---------------------------------------------------------------------------
# Audit store protocol (structural — no import dependency)
# ---------------------------------------------------------------------------

@runtime_checkable
class AuditStoreProtocol(Protocol):
    """Anything with a write(event: dict) method qualifies."""
    def write(self, event: Dict[str, Any]) -> None: ...


# ---------------------------------------------------------------------------
# Stale-callback type alias
# ---------------------------------------------------------------------------

#: Signature: ``callback(session_id: str, snapshot: dict) -> None``
StaleCallback = Callable[[str, Dict[str, Any]], None]


# ---------------------------------------------------------------------------
# Internal state record
# ---------------------------------------------------------------------------

class _SessionRecord:
    __slots__ = ("session_id", "registered_at", "last_seen", "metadata")

    def __init__(self, session_id: str, metadata: Dict[str, Any]) -> None:
        now = datetime.now(timezone.utc)
        self.session_id: str = session_id
        self.registered_at: datetime = now
        self.last_seen: datetime = now
        self.metadata: Dict[str, Any] = metadata

    def touch(self) -> None:
        self.last_seen = datetime.now(timezone.utc)

    def age_seconds(self) -> float:
        return (datetime.now(timezone.utc) - self.last_seen).total_seconds()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "registered_at": self.registered_at.isoformat(),
            "last_seen": self.last_seen.isoformat(),
            "age_seconds": round(self.age_seconds(), 3),
            "metadata": self.metadata,
        }


# ---------------------------------------------------------------------------
# Internal metrics counters
# ---------------------------------------------------------------------------

class _Metrics:
    """Simple lock-free counters (all mutations under HeartbeatMonitor._lock)."""
    __slots__ = ("pings", "evictions", "stale_fires", "registrations")

    def __init__(self) -> None:
        self.pings: int = 0
        self.evictions: int = 0
        self.stale_fires: int = 0
        self.registrations: int = 0

    def snapshot(self) -> Dict[str, int]:
        return {
            "pings": self.pings,
            "evictions": self.evictions,
            "stale_fires": self.stale_fires,
            "registrations": self.registrations,
        }


# ---------------------------------------------------------------------------
# HeartbeatMonitor
# ---------------------------------------------------------------------------

class HeartbeatMonitor:
    """
    Thread-safe heartbeat tracker for CGF agent sessions.

    Parameters
    ----------
    timeout_seconds : int
        How long (in seconds) a session may be silent before it is
        considered stale.  Default: 60.
    track_leases : bool
        When True, ``ping()`` validates the supplied lease expiry and
        raises ``LeaseExpiredError`` if the lease has already expired.
        Default: True.
    audit_store : AuditStoreProtocol, optional
        If supplied, every ping and eviction is written as a structured
        audit event via ``audit_store.write(event)``.
    """

    def __init__(
        self,
        timeout_seconds: int = 60,
        track_leases: bool = True,
        audit_store: Optional[AuditStoreProtocol] = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be a positive integer")
        self.timeout_seconds = timeout_seconds
        self.track_leases = track_leases
        self._audit_store = audit_store
        self._sessions: Dict[str, _SessionRecord] = {}
        self._callbacks: List[StaleCallback] = []
        self._metrics = _Metrics()
        self._lock = threading.Lock()

        # Store hooks — set of (hook_callable, namespace) tuples registered
        # via register_store().  Each callable receives structured event dicts
        # so that HeartbeatStore (and any future store) can persist events
        # without monkey-patching the monitor's methods.
        #
        # Event schema:
        #   {"event": "register" | "ping" | "unregister" | "evict_stale",
        #    "session_id": str, "namespace": str, "data": dict}
        self._store_hooks: List[tuple] = []  # List[Tuple[Callable, str]]

    # ------------------------------------------------------------------
    # Store registration (replaces HeartbeatStore.attach() monkey-patch)
    # ------------------------------------------------------------------

    def register_store(self, hook: Callable, namespace: str = "") -> None:
        """Register a persistence hook called on every state-change event.

        This is the preferred integration point for ``HeartbeatStore`` and
        similar backends.  It avoids monkey-patching ``register`` / ``ping``
        / ``unregister`` and is resilient to future signature changes.

        Parameters
        ----------
        hook : callable
            ``hook(event: dict) -> None``.  Errors are swallowed so a
            broken store cannot crash the monitor.
        namespace : str
            Tag injected into every event dict under ``"namespace"``.
        """
        with self._lock:
            self._store_hooks.append((hook, namespace))

    def _fire_store_hooks(self, event_type: str, session_id: str, data: Dict[str, Any]) -> None:
        """Invoke all registered store hooks (called *without* the lock held)."""
        for hook, namespace in self._store_hooks:
            try:
                hook({"event": event_type, "session_id": session_id,
                      "namespace": namespace, "data": data})
            except Exception:
                pass  # store errors must never affect monitor operation

    # ------------------------------------------------------------------
    # Callback management
    # ------------------------------------------------------------------

    def add_stale_callback(self, callback: StaleCallback) -> None:
        """
        Register a callable that is invoked when a session is evicted as stale.

        The callback receives ``(session_id: str, snapshot: dict)`` where
        ``snapshot`` is the final state of the session at eviction time.
        Callbacks are called *without* the monitor lock held, so they may
        safely call other monitor methods.

        Callbacks that raise are caught and silently swallowed to prevent
        one bad hook from breaking eviction of the remaining sessions.
        """
        with self._lock:
            self._callbacks.append(callback)

    def remove_stale_callback(self, callback: StaleCallback) -> bool:
        """Remove a previously registered callback.  Returns True if found."""
        with self._lock:
            try:
                self._callbacks.remove(callback)
                return True
            except ValueError:
                return False

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register(
        self,
        session_id: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """
        Register a new session.  Registering the same session_id again
        refreshes its last-seen timestamp and updates metadata.
        """
        with self._lock:
            if session_id in self._sessions:
                self._sessions[session_id].touch()
                if metadata:
                    self._sessions[session_id].metadata.update(metadata)
                snap = self._sessions[session_id].to_dict()
            else:
                self._sessions[session_id] = _SessionRecord(
                    session_id, metadata or {}
                )
                self._metrics.registrations += 1
                snap = self._sessions[session_id].to_dict()
        self._fire_store_hooks("register", session_id, snap)

    def unregister(self, session_id: str) -> bool:
        """
        Remove a session from the monitor.

        Returns True if the session existed and was removed, False otherwise.
        """
        with self._lock:
            if session_id in self._sessions:
                snap = self._sessions[session_id].to_dict()
                del self._sessions[session_id]
                self._metrics.evictions += 1
                existed = True
            else:
                snap = {}
                existed = False
        if existed:
            self._fire_store_hooks("unregister", session_id, snap)
        return existed

    # ------------------------------------------------------------------
    # Heartbeat operations
    # ------------------------------------------------------------------

    def ping(
        self,
        session_id: str,
        lease: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Record a heartbeat for *session_id*.

        Parameters
        ----------
        session_id : str
            The session to touch.
        lease : dict, optional
            A capability lease dict (as returned by ``issue_capability_lease``).
            When ``track_leases=True``, the lease's ``expires_at`` field is
            checked and ``LeaseExpiredError`` is raised if it has already
            passed.

        Returns
        -------
        dict
            A snapshot of the session record after the ping.

        Raises
        ------
        SessionNotFoundError
            If *session_id* has not been registered.
        LeaseExpiredError
            If *lease* is provided, ``track_leases`` is True, and the lease
            has expired.
        """
        with self._lock:
            record = self._sessions.get(session_id)
            if record is None:
                raise SessionNotFoundError(
                    f"Session '{session_id}' is not registered. "
                    "Call register() before ping()."
                )

            # Validate lease before touching the session timestamp.
            if lease is not None and self.track_leases:
                _validate_lease(lease)

            record.touch()
            self._metrics.pings += 1
            snapshot = record.to_dict()
            audit_store = self._audit_store

        # Audit outside the lock (write may be slow / block on I/O).
        if audit_store is not None:
            _write_audit(audit_store, "heartbeat.ping", session_id, snapshot)

        self._fire_store_hooks("ping", session_id, snapshot)
        return snapshot

    # ------------------------------------------------------------------
    # Health queries
    # ------------------------------------------------------------------

    def is_alive(self, session_id: str) -> bool:
        """
        Return True if *session_id* is registered and has been seen within
        ``timeout_seconds``.
        """
        with self._lock:
            record = self._sessions.get(session_id)
            if record is None:
                return False
            return record.age_seconds() < self.timeout_seconds

    def is_stale(self, session_id: str) -> bool:
        """Return True if *session_id* is registered but has timed out."""
        with self._lock:
            record = self._sessions.get(session_id)
            if record is None:
                return False
            return record.age_seconds() >= self.timeout_seconds

    def status(self, session_id: str) -> Dict[str, Any]:
        """
        Return a health snapshot for a single session.

        Raises ``SessionNotFoundError`` if the session does not exist.
        """
        with self._lock:
            record = self._sessions.get(session_id)
            if record is None:
                raise SessionNotFoundError(session_id)
            snapshot = record.to_dict()
        snapshot["alive"] = snapshot["age_seconds"] < self.timeout_seconds
        snapshot["timeout_seconds"] = self.timeout_seconds
        return snapshot

    # ------------------------------------------------------------------
    # Bulk / eviction helpers
    # ------------------------------------------------------------------

    def list_sessions(self, *, only_stale: bool = False) -> List[Dict[str, Any]]:
        """
        Return a list of session snapshots.

        Parameters
        ----------
        only_stale : bool
            When True, only stale (timed-out) sessions are returned.
        """
        with self._lock:
            records = list(self._sessions.values())
        results = []
        for r in records:
            snap = r.to_dict()
            snap["alive"] = snap["age_seconds"] < self.timeout_seconds
            if only_stale and snap["alive"]:
                continue
            results.append(snap)
        return results

    def evict(self, session_id: str) -> bool:
        """
        Remove *session_id* from the monitor (alias for ``unregister``).
        Returns True if the session was present and removed.
        """
        return self.unregister(session_id)

    def evict_stale(self) -> List[str]:
        """
        Remove all sessions that have exceeded ``timeout_seconds``.

        For each stale session, registered on-stale callbacks are called
        (outside the lock, in registration order).  If a callback raises,
        the exception is suppressed and the remaining callbacks still run.

        Returns a list of the session_ids that were evicted.
        """
        with self._lock:
            stale_items = [
                (sid, rec.to_dict())
                for sid, rec in self._sessions.items()
                if rec.age_seconds() >= self.timeout_seconds
            ]
            for sid, _ in stale_items:
                del self._sessions[sid]
            self._metrics.evictions += len(stale_items)
            callbacks = list(self._callbacks)
            audit_store = self._audit_store

        evicted_ids = [sid for sid, _ in stale_items]

        for sid, snap in stale_items:
            # Audit
            if audit_store is not None:
                _write_audit(audit_store, "heartbeat.evict", sid, snap)
            # Store hooks
            self._fire_store_hooks("evict_stale", sid, snap)
            # Callbacks
            with self._lock:
                self._metrics.stale_fires += len(callbacks)
            for cb in callbacks:
                try:
                    cb(sid, snap)
                except Exception:
                    pass  # never let a hook crash the eviction loop

        return evicted_ids

    def reset(self) -> None:
        """Remove all sessions.  Useful for testing."""
        with self._lock:
            self._sessions.clear()

    # ------------------------------------------------------------------
    # Metrics
    # ------------------------------------------------------------------

    def metrics(self) -> Dict[str, Any]:
        """
        Return a live metrics snapshot.

        Keys
        ----
        pings           : total successful pings since construction
        evictions       : total sessions evicted (manual + stale)
        stale_fires     : total callback invocations triggered by staleness
        registrations   : total new sessions registered
        active_sessions : number of currently tracked sessions
        stale_sessions  : number of currently tracked but timed-out sessions
        timeout_seconds : configured timeout
        """
        with self._lock:
            active = len(self._sessions)
            stale = sum(
                1 for r in self._sessions.values()
                if r.age_seconds() >= self.timeout_seconds
            )
            snap = self._metrics.snapshot()
        return {
            **snap,
            "active_sessions": active,
            "stale_sessions": stale,
            "timeout_seconds": self.timeout_seconds,
        }

    # ------------------------------------------------------------------
    # Repr
    # ------------------------------------------------------------------

    def __repr__(self) -> str:  # pragma: no cover
        with self._lock:
            n = len(self._sessions)
        return (
            f"<HeartbeatMonitor sessions={n} "
            f"timeout={self.timeout_seconds}s>"
        )


# ---------------------------------------------------------------------------
# Lease validation helper
# ---------------------------------------------------------------------------

def _validate_lease(lease: Dict[str, Any]) -> None:
    """Raise LeaseExpiredError if the lease's expires_at field is in the past."""
    expires_at_raw = lease.get("expires_at")
    if not expires_at_raw:
        return  # no expiry field — skip check
    try:
        expires_at = datetime.fromisoformat(expires_at_raw)
    except (ValueError, TypeError):
        return  # unparseable expiry — skip check
    now = datetime.now(timezone.utc)
    if expires_at.tzinfo is None:
        # Treat naive datetime as UTC for backward compatibility
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if now >= expires_at:
        raise LeaseExpiredError(
            f"Lease '{lease.get('lease_id', '?')}' expired at {expires_at_raw}. "
            "Re-issue via issue_capability_lease() before proceeding."
        )


# ---------------------------------------------------------------------------
# Audit helper
# ---------------------------------------------------------------------------

def _write_audit(
    store: AuditStoreProtocol,
    event_type: str,
    session_id: str,
    snapshot: Dict[str, Any],
) -> None:
    """Write a heartbeat audit event.  Errors are silently suppressed."""
    try:
        store.write({
            "event_id": str(uuid.uuid4()),
            "event_type": event_type,
            "actor": "heartbeat_monitor",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "session_id": session_id,
            "payload": snapshot,
        })
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Module-level default instance (opt-in convenience)
# ---------------------------------------------------------------------------

#: A process-wide default monitor with a 60-second timeout.
#: Import and use directly if you do not need per-agent customisation.
default_monitor: HeartbeatMonitor = HeartbeatMonitor(timeout_seconds=60)
