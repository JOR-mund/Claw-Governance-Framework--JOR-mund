"""
core.runtime.heartbeat_store
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

SQLite-backed persistence for heartbeat history.

Records every ping and eviction event so you can query session timelines,
detect flapping sessions, compute uptime, and feed dashboards.

Schema
------
``heartbeat_pings`` — one row per successful ping::

    ping_id       TEXT  PRIMARY KEY
    session_id    TEXT  NOT NULL
    namespace     TEXT  NOT NULL DEFAULT ''
    pinged_at     TEXT  NOT NULL   -- ISO-8601 UTC
    age_seconds   REAL  NOT NULL
    metadata      TEXT  NOT NULL   -- JSON blob

``heartbeat_sessions`` — one row per registered session (upserted)::

    session_id       TEXT  PRIMARY KEY
    namespace        TEXT  NOT NULL DEFAULT ''
    registered_at    TEXT  NOT NULL
    last_ping_at     TEXT
    evicted_at       TEXT           -- NULL if still active
    eviction_reason  TEXT           -- 'stale' | 'manual' | NULL
    metadata         TEXT  NOT NULL -- JSON blob

Usage::

    from core.runtime.heartbeat_store import HeartbeatStore

    store = HeartbeatStore("~/.cgfwork/heartbeat.db")

    # Attach to a monitor so all pings + evictions are persisted automatically.
    from core.runtime.heartbeat import HeartbeatMonitor
    monitor = HeartbeatMonitor(timeout_seconds=60)
    store.attach(monitor)

    # Or call manually:
    store.record_ping(session_id="abc", namespace="prod", age_seconds=0.5)
    store.record_eviction(session_id="abc", namespace="prod", reason="stale")

    # Query:
    pings = store.get_pings(session_id="abc")
    history = store.session_history(namespace="prod", limit=100)
    stats   = store.session_stats(session_id="abc")
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


_CREATE_PINGS = """
CREATE TABLE IF NOT EXISTS heartbeat_pings (
    ping_id     TEXT PRIMARY KEY,
    session_id  TEXT NOT NULL,
    namespace   TEXT NOT NULL DEFAULT '',
    pinged_at   TEXT NOT NULL,
    age_seconds REAL NOT NULL,
    metadata    TEXT NOT NULL DEFAULT '{}'
)
"""

_CREATE_SESSIONS = """
CREATE TABLE IF NOT EXISTS heartbeat_sessions (
    session_id       TEXT PRIMARY KEY,
    namespace        TEXT NOT NULL DEFAULT '',
    registered_at    TEXT NOT NULL,
    last_ping_at     TEXT,
    evicted_at       TEXT,
    eviction_reason  TEXT,
    metadata         TEXT NOT NULL DEFAULT '{}'
)
"""

_IDX_PINGS_SID   = "CREATE INDEX IF NOT EXISTS idx_hp_sid ON heartbeat_pings(session_id)"
_IDX_PINGS_NS    = "CREATE INDEX IF NOT EXISTS idx_hp_ns  ON heartbeat_pings(namespace)"
_IDX_PINGS_AT    = "CREATE INDEX IF NOT EXISTS idx_hp_at  ON heartbeat_pings(pinged_at)"
_IDX_SESSIONS_NS = "CREATE INDEX IF NOT EXISTS idx_hs_ns  ON heartbeat_sessions(namespace)"


class HeartbeatStore:
    """
    SQLite store for heartbeat ping history and session lifecycle records.

    Parameters
    ----------
    path : str | Path
        Path to the SQLite database file.  Created (including parent dirs)
        if it does not exist.  Use ``":memory:"`` for an in-process store.
    """

    def __init__(self, path: str | Path) -> None:
        if str(path) != ":memory:":
            p = Path(path).expanduser()
            p.parent.mkdir(parents=True, exist_ok=True)
            self._path = str(p)
        else:
            self._path = ":memory:"

        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._init_schema()

    # ------------------------------------------------------------------
    # Schema
    # ------------------------------------------------------------------

    def _init_schema(self) -> None:
        cur = self._conn.cursor()
        # WAL mode: concurrent readers are not blocked by writers, which is
        # critical for HeartbeatStore because the background runner writes
        # ping events while the CLI / metrics endpoint reads them.
        cur.execute("PRAGMA journal_mode=WAL")
        for stmt in (_CREATE_PINGS, _CREATE_SESSIONS,
                     _IDX_PINGS_SID, _IDX_PINGS_NS, _IDX_PINGS_AT,
                     _IDX_SESSIONS_NS):
            cur.execute(stmt)
        self._conn.commit()

    # ------------------------------------------------------------------
    # Attach to a HeartbeatMonitor
    # ------------------------------------------------------------------

    def attach(self, monitor: Any, namespace: str = "") -> None:
        """Wire this store into *monitor* so pings and evictions are persisted
        automatically.

        Uses ``monitor.register_store()`` — the stable callback API added to
        ``HeartbeatMonitor`` — instead of monkey-patching ``register`` /
        ``ping`` / ``unregister``.  If *monitor* does not expose
        ``register_store`` (e.g. a custom implementation) this method falls
        back gracefully to registering a stale callback only.

        Parameters
        ----------
        monitor : HeartbeatMonitor
            The monitor to attach to.
        namespace : str
            Namespace tag applied to all persisted events.
        """
        # Guard against double-attach.
        if getattr(monitor, '_heartbeat_store_attached', False):
            raise RuntimeError(
                "A HeartbeatStore is already attached to this monitor. "
                "Attaching a second store would double-count all events."
            )
        object.__setattr__(monitor, '_heartbeat_store_attached', True)

        store = self

        def _handle_event(event: dict) -> None:
            etype      = event.get("event", "")
            session_id = event.get("session_id", "")
            ns         = event.get("namespace", namespace)
            data       = event.get("data", {})

            if etype == "register":
                store.record_session(
                    session_id=session_id,
                    namespace=ns,
                    metadata=data.get("metadata", {}),
                    registered_at=data.get("registered_at"),
                )
            elif etype == "ping":
                store.record_ping(
                    session_id=session_id,
                    namespace=ns,
                    age_seconds=data.get("age_seconds", 0.0),
                    metadata=data.get("metadata", {}),
                    pinged_at=data.get("last_seen"),
                )
            elif etype in ("unregister", "evict_stale"):
                reason = "stale" if etype == "evict_stale" else "manual"
                store.record_eviction(
                    session_id=session_id,
                    namespace=ns,
                    reason=reason,
                )

        if hasattr(monitor, "register_store"):
            monitor.register_store(_handle_event, namespace=namespace)
        else:
            # Legacy / custom monitor: fall back to stale-callback only.
            def _evict_cb(session_id: str, snap: dict) -> None:
                store.record_eviction(
                    session_id=session_id,
                    namespace=namespace,
                    reason="stale",
                )
            monitor.add_stale_callback(_evict_cb)

    # ------------------------------------------------------------------
    # Write API
    # ------------------------------------------------------------------

    def record_session(
        self,
        session_id: str,
        namespace: str = "",
        metadata: Dict[str, Any] | None = None,
        registered_at: str | None = None,
    ) -> None:
        """Upsert a session registration record."""
        now = registered_at or datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO heartbeat_sessions
                    (session_id, namespace, registered_at, metadata)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    namespace     = excluded.namespace,
                    registered_at = excluded.registered_at,
                    metadata      = excluded.metadata,
                    evicted_at    = NULL,
                    eviction_reason = NULL
                """,
                (session_id, namespace, now, json.dumps(metadata or {})),
            )
            self._conn.commit()

    def record_ping(
        self,
        session_id: str,
        namespace: str = "",
        age_seconds: float = 0.0,
        metadata: Dict[str, Any] | None = None,
        pinged_at: str | None = None,
    ) -> str:
        """Insert a ping record.  Returns the new ping_id."""
        ping_id = str(uuid.uuid4())
        now = pinged_at or datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO heartbeat_pings
                    (ping_id, session_id, namespace, pinged_at, age_seconds, metadata)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (ping_id, session_id, namespace, now, age_seconds,
                 json.dumps(metadata or {})),
            )
            self._conn.execute(
                "UPDATE heartbeat_sessions SET last_ping_at = ? WHERE session_id = ?",
                (now, session_id),
            )
            self._conn.commit()
        return ping_id

    def record_eviction(
        self,
        session_id: str,
        namespace: str = "",
        reason: str = "manual",
        evicted_at: str | None = None,
    ) -> None:
        """Mark a session as evicted."""
        now = evicted_at or datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._conn.execute(
                """
                UPDATE heartbeat_sessions
                SET evicted_at = ?, eviction_reason = ?
                WHERE session_id = ?
                """,
                (now, reason, session_id),
            )
            self._conn.commit()

    # ------------------------------------------------------------------
    # Read API
    # ------------------------------------------------------------------

    def get_pings(
        self,
        session_id: Optional[str] = None,
        namespace: Optional[str] = None,
        since: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """
        Return ping records, optionally filtered.

        Parameters
        ----------
        session_id : str, optional
        namespace  : str, optional
        since      : ISO-8601 timestamp — only pings after this time
        limit      : max rows returned (default 100)
        """
        clauses = []
        params: List[Any] = []
        if session_id:
            clauses.append("session_id = ?")
            params.append(session_id)
        if namespace is not None:
            clauses.append("namespace = ?")
            params.append(namespace)
        if since:
            clauses.append("pinged_at >= ?")
            params.append(since)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM heartbeat_pings {where} ORDER BY pinged_at DESC LIMIT ?",
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    def session_history(
        self,
        namespace: Optional[str] = None,
        include_evicted: bool = True,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Return session records ordered by registration time (newest first)."""
        clauses = []
        params: List[Any] = []
        if namespace is not None:
            clauses.append("namespace = ?")
            params.append(namespace)
        if not include_evicted:
            clauses.append("evicted_at IS NULL")
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM heartbeat_sessions {where} ORDER BY registered_at DESC LIMIT ?",
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    def session_stats(self, session_id: str) -> Dict[str, Any]:
        """
        Return aggregated ping statistics for a single session.

        Keys
        ----
        session_id, namespace, registered_at, last_ping_at,
        evicted_at, eviction_reason, ping_count,
        avg_age_seconds, max_age_seconds, min_age_seconds
        """
        with self._lock:
            session = self._conn.execute(
                "SELECT * FROM heartbeat_sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if session is None:
                return {}
            agg = self._conn.execute(
                """
                SELECT COUNT(*) AS ping_count,
                       AVG(age_seconds) AS avg_age,
                       MAX(age_seconds) AS max_age,
                       MIN(age_seconds) AS min_age
                FROM heartbeat_pings WHERE session_id = ?
                """,
                (session_id,),
            ).fetchone()
        result = dict(session)
        result.update({
            "ping_count":       agg["ping_count"] or 0,
            "avg_age_seconds":  round(agg["avg_age"] or 0.0, 4),
            "max_age_seconds":  round(agg["max_age"] or 0.0, 4),
            "min_age_seconds":  round(agg["min_age"] or 0.0, 4),
        })
        return result

    def ping_count(self, session_id: Optional[str] = None) -> int:
        """Return total ping count, optionally filtered by session."""
        with self._lock:
            if session_id:
                row = self._conn.execute(
                    "SELECT COUNT(*) FROM heartbeat_pings WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT COUNT(*) FROM heartbeat_pings",
                ).fetchone()
        return row[0]

    def purge_pings(self, before: str) -> int:
        """
        Delete ping records older than *before* (ISO-8601 timestamp).
        Returns the number of rows deleted.
        """
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM heartbeat_pings WHERE pinged_at < ?", (before,)
            )
            self._conn.commit()
        return cur.rowcount

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()
