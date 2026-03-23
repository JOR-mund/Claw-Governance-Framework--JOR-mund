from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from core.memory.models import MemoryQuery, MemoryRecord
from core.memory.ttl import apply_default_ttl, is_memory_expired


class SQLiteMemoryStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            # WAL mode allows concurrent reads alongside a single writer,
            # eliminating the write-lock contention that the default DELETE
            # journal mode causes when the heartbeat runner and request handler
            # access the DB simultaneously.
            self.conn.execute("PRAGMA journal_mode=WAL")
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
                self.conn.execute(
                    "ALTER TABLE memory_records ADD COLUMN namespace TEXT NOT NULL DEFAULT 'default'"
                )
            except sqlite3.OperationalError:
                pass  # Column already exists — normal on fresh databases

            # Indexes that make the common WHERE clauses fast.
            # These are safe to run on existing DBs (IF NOT EXISTS).
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_mr_ns   ON memory_records(namespace)"
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_mr_type ON memory_records(memory_type)"
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_mr_exp  ON memory_records(expires_at)"
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_mr_ns_type ON memory_records(namespace, memory_type)"
            )
            self.conn.commit()

    def add(self, record: MemoryRecord) -> None:
        rec = apply_default_ttl(record)
        with self._lock:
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
        # Build a SQL query that leverages the indexes for the most selective
        # filters (namespace, memory_type, expires_at) before pulling rows
        # into Python.  Full-text keyword matching and tag/source filtering
        # are applied in Python after the indexed pre-filter.
        clauses: list[str] = []
        params: list = []

        if query.namespace is not None:
            clauses.append("namespace = ?")
            params.append(query.namespace)
        if query.memory_types:
            placeholders = ",".join("?" * len(query.memory_types))
            clauses.append(f"memory_type IN ({placeholders})")
            params.extend(query.memory_types)
        # Exclude definitively-expired rows at the DB level when expires_at is set.
        from datetime import datetime, timezone as _tz
        now_iso = datetime.now(_tz.utc).isoformat()
        clauses.append("(expires_at IS NULL OR expires_at = '' OR expires_at > ?)")
        params.append(now_iso)

        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT * FROM memory_records {where}"

        with self._lock:
            rows = self.conn.execute(sql, params).fetchall()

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
            # is_memory_expired is a final guard for edge-cases the SQL missed
            if is_memory_expired(rec):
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
        # Use a sentinel max_results of 0 to mean "no limit" in the search path.
        # The search() method applies the SQL WHERE clauses and Python-side TTL
        # filtering, so we reuse it here rather than bypassing it.
        q = MemoryQuery(query='', max_results=0, namespace=namespace)
        clauses: list[str] = []
        params: list = []
        if namespace is not None:
            clauses.append("namespace = ?")
            params.append(namespace)
        from datetime import datetime, timezone as _tz
        now_iso = datetime.now(_tz.utc).isoformat()
        clauses.append("(expires_at IS NULL OR expires_at = '' OR expires_at > ?)")
        params.append(now_iso)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT * FROM memory_records {where}"
        with self._lock:
            rows = self.conn.execute(sql, params).fetchall()
        results: list[MemoryRecord] = []
        for row in rows:
            from core.memory.ttl import is_memory_expired as _exp
            rec = MemoryRecord(
                memory_id=row[0], memory_type=row[1], content=row[2],
                tags=__import__('json').loads(row[3]),
                source_refs=__import__('json').loads(row[4]),
                confidence=row[5], sensitivity=row[6],
                metadata=__import__('json').loads(row[7]),
                created_at=row[8], updated_at=row[9], expires_at=row[10],
                last_accessed_at=row[11],
                namespace=row[12] if len(row) > 12 else 'default',
            )
            if not _exp(rec):
                results.append(rec)
        return results

    def delete(self, memory_id: str) -> bool:
        with self._lock:
            cursor = self.conn.execute(
                'DELETE FROM memory_records WHERE memory_id = ?', (memory_id,)
            )
            self.conn.commit()
        return cursor.rowcount > 0
