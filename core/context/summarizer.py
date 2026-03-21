from __future__ import annotations
from typing import Any, Dict, List


def summarize_context_items(items: List[Dict[str, Any]], max_items: int = 5) -> Dict[str, Any]:
    head = items[:max_items]
    summary_lines = []
    for item in head:
        content = item.get('content', '').strip().replace('\n', ' ')
        short = content[:120] + ('...' if len(content) > 120 else '')
        summary_lines.append(f"- [{item.get('kind', 'note')}] {short}")
    return {
        'included_items': len(head),
        'dropped_items': max(0, len(items) - len(head)),
        'summary': '\n'.join(summary_lines),
    }
