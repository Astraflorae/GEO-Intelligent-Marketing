"""Optional retrieval diagnostics for debug=true."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ChannelStats:
    structured_candidates: int = 0
    structured_after_filter: int = 0
    keyword_passages: int = 0
    vector_passages: int = 0
    embed_status: str = "skip"
    dropped: list[dict[str, str]] = field(default_factory=list)
    stages: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        return {
            "structured_candidates": self.structured_candidates,
            "structured_after_filter": self.structured_after_filter,
            "keyword_passages": self.keyword_passages,
            "vector_passages": self.vector_passages,
            "embed_status": self.embed_status,
            "dropped": self.dropped,
            "stages": self.stages,
        }
