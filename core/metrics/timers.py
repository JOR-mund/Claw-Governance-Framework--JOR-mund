from __future__ import annotations

from collections import defaultdict


class TimerRegistry:
    def __init__(self) -> None:
        self._values: dict[str, list[float]] = defaultdict(list)

    def observe(self, name: str, seconds: float) -> None:
        self._values[name].append(seconds)

    def snapshot(self) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for name, values in self._values.items():
            if not values:
                continue
            out[name] = {'count': float(len(values)), 'avg': sum(values) / len(values), 'max': max(values)}
        return out
