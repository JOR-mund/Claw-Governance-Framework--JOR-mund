from __future__ import annotations

from typing import Any, Dict


def export_metrics_snapshot(*, counters: Dict[str, int], timers: Dict[str, Dict[str, float]], tokens: Dict[str, Any]) -> Dict[str, Any]:
    return {'counters': counters, 'timers': timers, 'tokens': tokens}
