"""Language model protocol. Moved from qa/adapter.py."""

from __future__ import annotations

from collections.abc import Iterator


class ModelCallError(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class LanguageModel:
    name = ""
    provider = ""
    last_finish_reason = ""
    last_reasoning_chars = 0

    def complete(self, messages: list[dict[str, str]]) -> str:
        raise NotImplementedError

    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        yield self.complete(messages)
