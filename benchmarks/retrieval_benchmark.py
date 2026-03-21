from __future__ import annotations

from typing import Iterable


def benchmark_retrieval(selected_items: Iterable[str], *, budget_tokens: int) -> dict[str, int]:
    items = list(selected_items)
    estimated = sum(len(item.split()) for item in items)
    return {'selected_items': len(items), 'estimated_tokens': estimated, 'budget_tokens': budget_tokens}


if __name__ == '__main__':
    print(benchmark_retrieval(['short context', 'another chunk'], budget_tokens=256))
