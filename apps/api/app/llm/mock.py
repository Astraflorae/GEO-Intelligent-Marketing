"""In-process mock. Tests inject behavior; never billed."""

from collections.abc import Iterator

from app.llm.base import LanguageModel


class MockModel(LanguageModel):
    name = "mock"
    provider = "mock"

    def __init__(self, answer: str = "") -> None:
        self.answer = answer

    def complete(self, messages: list[dict[str, str]]) -> str:
        return self.answer

    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        yield self.complete(messages)
