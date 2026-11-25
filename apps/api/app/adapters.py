from typing import Protocol


class SearchAdapter(Protocol):
    name: str
    connected: bool

    def search(self, prompt: str) -> None:
        """Reserved for a future live model call. This phase must not invoke it."""


class ReservedAdapter:
    """A named platform slot. It cannot return monitoring results until a live client is attached."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.connected = False

    def search(self, prompt: str) -> None:
        raise RuntimeError(f"{self.name} 尚未接入，不能返回监测结果。")


PLATFORMS: tuple[ReservedAdapter, ...] = (
    ReservedAdapter("示意模型 A"),
    ReservedAdapter("示意模型 B"),
    ReservedAdapter("示意模型 C"),
)


def platform_names() -> tuple[str, ...]:
    return tuple(item.name for item in PLATFORMS)
