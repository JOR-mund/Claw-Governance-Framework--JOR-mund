"""
core.runtime.heartbeat_namespace
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Multi-tenant heartbeat support: one ``HeartbeatNamespaceRouter`` wraps multiple
``HeartbeatMonitor`` instances — one per namespace — so sessions in different
tenants / environments are fully isolated from one another.

Each namespace gets its own timeout setting, callback list, audit store, and
metrics counters.  Cross-namespace operations (list_all, evict_all_stale,
global_metrics) aggregate across all managed monitors.

Usage::

    from core.runtime.heartbeat_namespace import HeartbeatNamespaceRouter

    router = HeartbeatNamespaceRouter(default_timeout=60)

    # Create (or get) a namespace-scoped monitor:
    prod  = router.namespace("prod",  timeout_seconds=30)
    stage = router.namespace("stage", timeout_seconds=120)

    prod.register("session-a")
    stage.register("session-b")

    prod.ping("session-a")

    # Global aggregation:
    print(router.global_metrics())
    stale = router.evict_all_stale()  # evicts across every namespace

    # Inspect a specific namespace:
    info = router.namespace_info("prod")

Integration with SimpleAgent::

    from simple_agent import SimpleAgent
    from core.runtime.heartbeat_namespace import HeartbeatNamespaceRouter

    router = HeartbeatNamespaceRouter()
    agent  = SimpleAgent(heartbeat_monitor=router.namespace("prod"))
"""
from __future__ import annotations

import threading
from typing import Any, Dict, List, Optional

from .heartbeat import HeartbeatMonitor, StaleCallback


class HeartbeatNamespaceRouter:
    """
    Multi-tenant router that manages one ``HeartbeatMonitor`` per namespace.

    Parameters
    ----------
    default_timeout : int
        Default ``timeout_seconds`` applied to newly created namespaces.
        Default: 60.
    default_track_leases : bool
        Default ``track_leases`` setting for new namespaces.  Default: True.
    """

    def __init__(
        self,
        default_timeout: int = 60,
        default_track_leases: bool = True,
    ) -> None:
        self._default_timeout = default_timeout
        self._default_track_leases = default_track_leases
        self._monitors: Dict[str, HeartbeatMonitor] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Namespace management
    # ------------------------------------------------------------------

    def namespace(
        self,
        name: str,
        *,
        timeout_seconds: Optional[int] = None,
        track_leases: Optional[bool] = None,
        audit_store: Optional[Any] = None,
    ) -> HeartbeatMonitor:
        """
        Return the ``HeartbeatMonitor`` for *name*, creating it if necessary.

        Parameters
        ----------
        name : str
            Namespace identifier (e.g. ``"prod"``, ``"tenant-42"``).
        timeout_seconds : int, optional
            Override the default timeout for this namespace.  Only applied
            when the namespace is first created; ignored on subsequent calls.
        track_leases : bool, optional
            Override the default lease-tracking setting.
        audit_store : AuditStoreProtocol, optional
            Audit store for this namespace.

        Returns
        -------
        HeartbeatMonitor
            The monitor bound to *name*.
        """
        with self._lock:
            if name not in self._monitors:
                self._monitors[name] = HeartbeatMonitor(
                    timeout_seconds=timeout_seconds or self._default_timeout,
                    track_leases=track_leases if track_leases is not None else self._default_track_leases,
                    audit_store=audit_store,
                )
            return self._monitors[name]

    def drop_namespace(self, name: str) -> bool:
        """
        Remove a namespace and its monitor.  All sessions in that namespace
        are discarded without firing callbacks.

        Returns True if the namespace existed and was removed.
        """
        with self._lock:
            if name in self._monitors:
                del self._monitors[name]
                return True
            return False

    def list_namespaces(self) -> List[str]:
        """Return a sorted list of all registered namespace names."""
        with self._lock:
            return sorted(self._monitors.keys())

    def namespace_info(self, name: str) -> Dict[str, Any]:
        """
        Return a summary dict for a single namespace.

        Raises ``KeyError`` if the namespace does not exist.
        """
        with self._lock:
            monitor = self._monitors.get(name)
            if monitor is None:
                raise KeyError(f"Namespace '{name}' not found.")
        m = monitor.metrics()
        return {
            "namespace": name,
            "timeout_seconds": m["timeout_seconds"],
            "active_sessions": m["active_sessions"],
            "stale_sessions": m["stale_sessions"],
            "pings": m["pings"],
            "evictions": m["evictions"],
        }

    # ------------------------------------------------------------------
    # Cross-namespace operations
    # ------------------------------------------------------------------

    def global_metrics(self) -> Dict[str, Any]:
        """
        Aggregate metrics across all namespaces.

        Returns a dict with totals for each counter/gauge, plus a
        per-namespace breakdown under ``"namespaces"``.
        """
        with self._lock:
            items = list(self._monitors.items())

        totals: Dict[str, int] = {
            "pings": 0,
            "evictions": 0,
            "stale_fires": 0,
            "registrations": 0,
            "active_sessions": 0,
            "stale_sessions": 0,
        }
        breakdown: Dict[str, Dict[str, Any]] = {}
        for name, monitor in items:
            m = monitor.metrics()
            for key in totals:
                totals[key] += m.get(key, 0)
            breakdown[name] = m

        return {
            **totals,
            "namespace_count": len(items),
            "namespaces": breakdown,
        }

    def evict_all_stale(self) -> Dict[str, List[str]]:
        """
        Call ``evict_stale()`` on every namespace's monitor.

        Returns a dict mapping namespace → list of evicted session IDs.
        Only namespaces that actually evicted sessions are included.
        """
        with self._lock:
            items = list(self._monitors.items())

        result: Dict[str, List[str]] = {}
        for name, monitor in items:
            evicted = monitor.evict_stale()
            if evicted:
                result[name] = evicted
        return result

    def list_all_sessions(self, *, only_stale: bool = False) -> Dict[str, List[Dict[str, Any]]]:
        """
        Return session snapshots from every namespace.

        Returns a dict mapping namespace → list of session snapshot dicts.
        """
        with self._lock:
            items = list(self._monitors.items())

        result: Dict[str, List[Dict[str, Any]]] = {}
        for name, monitor in items:
            sessions = monitor.list_sessions(only_stale=only_stale)
            if sessions:
                result[name] = sessions
        return result

    def add_stale_callback_all(self, callback: StaleCallback) -> None:
        """
        Register *callback* on every existing namespace's monitor.

        Note: namespaces created *after* this call do NOT automatically
        receive the callback — call ``monitor.add_stale_callback()`` on
        newly created namespaces if needed.
        """
        with self._lock:
            monitors = list(self._monitors.values())
        for monitor in monitors:
            monitor.add_stale_callback(callback)

    # ------------------------------------------------------------------
    # Convenience: register / ping by namespace
    # ------------------------------------------------------------------

    def register(self, namespace: str, session_id: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        """Register *session_id* in *namespace* (creating the namespace if needed)."""
        self.namespace(namespace).register(session_id, metadata)

    def ping(self, namespace: str, session_id: str, lease: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Ping *session_id* in *namespace*.  Namespace must exist."""
        with self._lock:
            monitor = self._monitors.get(namespace)
        if monitor is None:
            raise KeyError(f"Namespace '{namespace}' not found. Call register() first.")
        return monitor.ping(session_id, lease)

    def is_alive(self, namespace: str, session_id: str) -> bool:
        """Return True if *session_id* is alive in *namespace*."""
        with self._lock:
            monitor = self._monitors.get(namespace)
        if monitor is None:
            return False
        return monitor.is_alive(session_id)

    # ------------------------------------------------------------------
    # Repr
    # ------------------------------------------------------------------

    def __repr__(self) -> str:  # pragma: no cover
        with self._lock:
            n = len(self._monitors)
        return f"<HeartbeatNamespaceRouter namespaces={n}>"
