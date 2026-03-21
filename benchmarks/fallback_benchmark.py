from __future__ import annotations

from core.runtime.error_policy import resolve_fallback


def benchmark_fallback(failure_type: str) -> dict[str, object]:
    return resolve_fallback(failure_type)


if __name__ == '__main__':
    print(benchmark_fallback('dependency_unavailable'))
