from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict


class ReplayStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text('{}', encoding='utf-8')

    def _load(self) -> Dict[str, Any]:
        return json.loads(self.path.read_text(encoding='utf-8'))

    def _save(self, payload: Dict[str, Any]) -> None:
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')

    def put(self, request_id: str, record: Dict[str, Any]) -> None:
        payload = self._load()
        payload[request_id] = record
        self._save(payload)

    def get(self, request_id: str) -> Dict[str, Any] | None:
        return self._load().get(request_id)
