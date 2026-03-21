from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TokenStats:
    input_tokens: int = 0
    output_tokens: int = 0
    retrieval_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens + self.retrieval_tokens

    def add(self, *, input_tokens: int = 0, output_tokens: int = 0, retrieval_tokens: int = 0) -> None:
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.retrieval_tokens += retrieval_tokens
