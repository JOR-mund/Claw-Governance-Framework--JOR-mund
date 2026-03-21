from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class MemoryRecord:
    memory_id: str
    memory_type: str
    content: str
    tags: List[str] = field(default_factory=list)
    source_refs: List[str] = field(default_factory=list)
    confidence: str = 'medium'
    sensitivity: str = 'normal'
    metadata: Dict[str, Any] = field(default_factory=dict)
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    expires_at: Optional[str] = None
    last_accessed_at: Optional[str] = None
    # Namespace for multi-project / multi-context isolation (e.g. "work", "personal", "project-A")
    namespace: str = 'default'


@dataclass
class MemoryQuery:
    query: str
    memory_types: List[str] = field(default_factory=list)
    required_tags: List[str] = field(default_factory=list)
    max_results: int = 5
    # Filter to a specific namespace; None means query all namespaces
    namespace: Optional[str] = 'default'
