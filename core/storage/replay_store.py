from __future__ import annotations

"""core.storage.replay_store
~~~~~~~~~~~~~~~~~~~~~~~~~~~

SQLite-backed replay store that replaces the original full-JSON-file
implementation.  The old design serialised the entire dict on every
``put`` and ``get``, giving O(N) I/O as the number of records grew.
This implementation stores each record as an individual SQLite row so
reads and writes are O(1) regardless of how many records exist.

The public API (``put`` / ``get``) is unchanged, so existing callers
require no modification.
"""

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, Optional


_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS replay_records (
    request_id TEXT PRIMARY KEY,
    record     TEXT NOT NULL
)
"""

_IDX_REQUEST_ID = (
    "CREATE INDEX IF NOT EXISTS idx_rr_request_id ON replay_records(request_id)"
)


class ReplayStore:
    """Thread-safe SQLite store for execution replay records.

    Parameters
    ----------
    path : str | Path
        Path to the SQLite file.  Parent directories are created
        automatically.  Use ``\":memory:\"`` for an ephemeral in-process
        store (useful in tests).
    """

    def __init__(self, path: str | Path) -> None:
        if str(path) == ":memory:":
            self._path = ":memory:"
        else:
            p = Path(path)
            p.parent.mkdir(parents=True, exist_ok=True)
            self._path = str(p)

        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._lock = threading.Lock()
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute(_CREATE_TABLE)
            self._conn.execute(_IDX_REQUEST_ID)
            self._conn.commit()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def put(self, request_id: str, record: Dict[str, Any]) -> None:
        """Upsert *record* keyed by *request_id*."""
        serialised = json.dumps(record, ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO replay_records (request_id, record)
                VALUES (?, ?)
                ON CONFLICT(request_id) DO UPDATE SET record = excluded.record
                """,
                (request_id, serialised),
            )
            self._conn.commit()

    def get(self, request_id: str) -> Optional[Dict[str, Any]]:
        """Return the record for *request_id*, or ``None`` if not found."""
        with self._lock:
            row = self._conn.execute(
                "SELECT record FROM replay_records WHERE request_id = ?",
                (request_id,),
            ).fetchone()
        if row is None:
            return None
        return json.loads(row[0])

    def delete(self, request_id: str) -> bool:
        """Delete the record for *request_id*.  Returns ``True`` if it existed."""
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM replay_records WHERE request_id = ?",
                (request_id,),
            )
            self._conn.commit()
        return cur.rowcount > 0

    def list_ids(self) -> list[str]:
        """Return all stored request IDs (unordered)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT request_id FROM replay_records"
            ).fetchall()
        return [r[0] for r in rows]

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()
