from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict


class SQLiteAuditStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False + _lock: audit events can be written from the
        # heartbeat monitor (background thread) and from the main request path
        # concurrently, so the connection must be safe for multi-threaded use.
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            # WAL mode: allows concurrent reads while a write is in progress,
            # which matters when heartbeat monitor writes audit events from a
            # background thread while the main thread reads them.
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute(
                'CREATE TABLE IF NOT EXISTS audit_events '
                '(event_id TEXT PRIMARY KEY, payload TEXT NOT NULL)'
            )
            self.conn.commit()

    def write(self, event: Dict[str, Any]) -> None:
        event_id = event.get(
            'event_id',
            f"event-{abs(hash(json.dumps(event, sort_keys=True)))}",
        )
        with self._lock:
            self.conn.execute(
                'INSERT OR REPLACE INTO audit_events VALUES (?, ?)',
                (event_id, json.dumps(event, ensure_ascii=False)),
            )
            self.conn.commit()

    def list_all(self) -> list[Dict[str, Any]]:
        with self._lock:
            rows = self.conn.execute(
                'SELECT payload FROM audit_events ORDER BY rowid'
            ).fetchall()
        return [json.loads(row[0]) for row in rows]
