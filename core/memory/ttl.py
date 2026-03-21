from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from .models import MemoryRecord


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(value: str | None) -> Optional[datetime]:
    if not value:
        return None
    normalized = value.replace('Z', '+00:00')
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def is_memory_expired(record: MemoryRecord, now_iso: str | None = None) -> bool:
    expires_at = _parse_iso(record.expires_at)
    if not expires_at:
        return False
    now = _parse_iso(now_iso) if now_iso else datetime.now(timezone.utc)
    return now >= expires_at


def apply_default_ttl(record: MemoryRecord, *, now_iso: str | None = None) -> MemoryRecord:
    now = _parse_iso(now_iso) if now_iso else datetime.now(timezone.utc)
    if record.created_at is None:
        record.created_at = now.isoformat()
    if record.updated_at is None:
        record.updated_at = record.created_at
    if record.last_accessed_at is None:
        record.last_accessed_at = record.created_at
    if record.expires_at is not None:
        return record

    ttl_days = None
    memory_type = record.memory_type
    if memory_type == 'episodic':
        ttl_days = 14
    elif memory_type == 'inference':
        ttl_days = 7
    elif memory_type in {'project', 'task'}:
        ttl_days = 30
    elif memory_type == 'user':
        ttl_days = None

    override = record.metadata.get('ttl_days') if isinstance(record.metadata, dict) else None
    if override is not None:
        ttl_days = int(override)

    if ttl_days is not None:
        record.expires_at = (now + timedelta(days=ttl_days)).isoformat()
    return record
