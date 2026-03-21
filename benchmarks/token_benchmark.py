from __future__ import annotations

from typing import Iterable


def estimate_tokens(chunks: Iterable[str]) -> int:
    return sum(max(1, len(chunk.split())) for chunk in chunks)


if __name__ == '__main__':
    demo = ['control state summary', 'top-k context chunk', 'validator note']
    print({'estimated_tokens': estimate_tokens(demo)})
