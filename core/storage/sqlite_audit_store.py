from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict


class SQLiteAuditStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.execute('CREATE TABLE IF NOT EXISTS audit_events (event_id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        self.conn.commit()

    def write(self, event: Dict[str, Any]) -> None:
        event_id = event.get('event_id', f"event-{abs(hash(json.dumps(event, sort_keys=True)))}")
        self.conn.execute('INSERT OR REPLACE INTO audit_events VALUES (?, ?)', (event_id, json.dumps(event, ensure_ascii=False)))
        self.conn.commit()

    def list_all(self) -> list[Dict[str, Any]]:
        return [json.loads(row[0]) for row in self.conn.execute('SELECT payload FROM audit_events ORDER BY rowid').fetchall()]
