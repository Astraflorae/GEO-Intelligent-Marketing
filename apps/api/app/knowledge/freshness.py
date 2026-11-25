"""按 kind TTL 计算时效。basis 缺省则为 unknown。"""

from __future__ import annotations

from datetime import datetime

from app.knowledge.limits import FRESHNESS_TTL


def freshness_of(*, kind: str, basis: datetime | None, now: datetime) -> tuple[str, int]:
    if basis is None:
        return "unknown", 0
    if basis.tzinfo is None and now.tzinfo is not None:
        basis = basis.replace(tzinfo=now.tzinfo)
    elif now.tzinfo is None and basis.tzinfo is not None:
        now = now.replace(tzinfo=basis.tzinfo)
    days = max(0, int((now - basis).total_seconds() // 86400))
    fresh_max, aging_max = FRESHNESS_TTL.get(kind, FRESHNESS_TTL["products"])
    if days <= fresh_max:
        return "fresh", days
    if days <= aging_max:
        return "aging", days
    return "stale", days
