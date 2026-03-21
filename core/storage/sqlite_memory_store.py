from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from core.memory.models import MemoryQuery, MemoryRecord
from core.memory.ttl import apply_default_ttl, is_memory_expired


class SQLiteMemoryStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS memory_records (
                memory_id TEXT PRIMARY KEY,
                memory_type TEXT NOT NULL,
                content TEXT NOT NULL,
                tags TEXT NOT NULL,
                source_refs TEXT NOT NULL,
                confidence TEXT NOT NULL,
                sensitivity TEXT NOT NULL,
                metadata TEXT NOT NULL,
                created_at TEXT,
                updated_at TEXT,
                expires_at TEXT,
                last_accessed_at TEXT,
                namespace TEXT NOT NULL DEFAULT 'default'
            )
            """
        )
        # Migration: add namespace column to existing databases that predate this fix
        try:
            self.conn.execute("ALTER TABLE memory_records ADD COLUMN namespace TEXT NOT NULL DEFAULT 'default'")
        except sqlite3.OperationalError:
            pass  # Column already exists — normal on fresh databases
        self.conn.commit()

    def add(self, record: MemoryRecord) -> None:
        rec = apply_default_ttl(record)
        self.conn.execute(
            'INSERT OR REPLACE INTO memory_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (
                rec.memory_id,
                rec.memory_type,
                rec.content,
                json.dumps(rec.tags),
                json.dumps(rec.source_refs),
                rec.confidence,
                rec.sensitivity,
                json.dumps(rec.metadata),
                rec.created_at,
                rec.updated_at,
                rec.expires_at,
                rec.last_accessed_at,
                rec.namespace,
            ),
        )
        self.conn.commit()

    def search(self, query: MemoryQuery) -> list[MemoryRecord]:
        if query.namespace is not None:
            rows = self.conn.execute(
                'SELECT * FROM memory_records WHERE namespace = ?', (query.namespace,)
            ).fetchall()
        else:
            rows = self.conn.execute('SELECT * FROM memory_records').fetchall()

        results: list[tuple[int, MemoryRecord]] = []
        terms = [term.lower() for term in query.query.split() if term.strip()]
        for row in rows:
            rec = MemoryRecord(
                memory_id=row[0], memory_type=row[1], content=row[2],
                tags=json.loads(row[3]), source_refs=json.loads(row[4]),
                confidence=row[5], sensitivity=row[6], metadata=json.loads(row[7]),
                created_at=row[8], updated_at=row[9], expires_at=row[10],
                last_accessed_at=row[11],
                namespace=row[12] if len(row) > 12 else 'default',
            )
            if is_memory_expired(rec):
                continue
            if query.memory_types and rec.memory_type not in query.memory_types:
                continue
            if query.required_tags and not all(tag in rec.tags for tag in query.required_tags):
                continue
            haystack = ' '.join([rec.content, ' '.join(rec.tags), ' '.join(rec.source_refs)]).lower()
            score = sum(1 for term in terms if term in haystack)
            if terms and score == 0:
                continue
            results.append((score, rec))
        results.sort(key=lambda item: (item[0], len(item[1].source_refs)), reverse=True)
        return [rec for _, rec in results[: query.max_results]]

    def list_all(self, namespace: str | None = None) -> list[MemoryRecord]:
        return self.search(MemoryQuery(query='', max_results=10000, namespace=namespace))

    def delete(self, memory_id: str) -> bool:
        cursor = self.conn.execute('DELETE FROM memory_records WHERE memory_id = ?', (memory_id,))
        self.conn.commit()
        return cursor.rowcount > 0
