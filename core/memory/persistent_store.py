from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from .eviction import pick_eviction_candidates
from .models import MemoryRecord
from .store import InMemoryMemoryStore
from .ttl import apply_default_ttl


class JsonFileMemoryStore(InMemoryMemoryStore):
    """Simple JSONL-backed memory store for cross-session persistence.

    Each line stores one MemoryRecord as a JSON object. The store loads all
    records into memory on startup and appends or rewrites as needed.
    """

    def __init__(self, path: str | Path, *, max_records: int | None = None) -> None:
        self.path = Path(path)
        self.max_records = max_records
        self.path.parent.mkdir(parents=True, exist_ok=True)
        super().__init__()
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        for line in self.path.read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            payload = json.loads(line)
            self._records.append(MemoryRecord(**payload))

    def _rewrite(self) -> None:
        lines = [json.dumps(record.__dict__, ensure_ascii=False) for record in self._records]
        self.path.write_text('\n'.join(lines) + ('\n' if lines else ''), encoding='utf-8')

    def _enforce_limits(self) -> None:
        if self.max_records is None:
            return
        keep, _evicted = pick_eviction_candidates(self._records, max_records=self.max_records)
        self._records = keep

    def add(self, record: MemoryRecord) -> None:
        super().add(record)
        self._enforce_limits()
        self._rewrite()

    def bulk_add(self, records: Iterable[MemoryRecord]) -> None:
        changed = False
        for record in records:
            prepared = apply_default_ttl(record)
            self._records.append(prepared)
            changed = True
        if changed:
            self._enforce_limits()
            self._rewrite()

    def delete(self, memory_id: str) -> bool:
        before = len(self._records)
        self._records = [r for r in self._records if r.memory_id != memory_id]
        changed = len(self._records) != before
        if changed:
            self._rewrite()
        return changed

    def upsert(self, record: MemoryRecord) -> None:
        self.delete(record.memory_id)
        self.add(record)

    def compact(self) -> None:
        if self.max_records is not None:
            self._enforce_limits()
        self._rewrite()
