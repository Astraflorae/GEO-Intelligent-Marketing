"""知识页五态标签。机器推导，不是 review_status。"""

from __future__ import annotations

from app.knowledge.limits import DISPLAY_UNKNOWN_BELOW

LABEL_CONFLICT = "存在冲突"
LABEL_STALE = "可能过期"
LABEL_UNKNOWN = "可信度未知"
LABEL_CHECK = "需核实"
LABEL_OK = "可信"
LABEL_REJECTED = "已拒绝"


def display_label(
    *,
    review_status: str,
    trust_status: str,
    conflict_group_id: str | None,
    freshness_status: str,
    source_class: str,
    credibility_score: int,
) -> str:
    if review_status == "rejected":
        return LABEL_REJECTED
    if conflict_group_id or trust_status == "conflict":
        return LABEL_CONFLICT
    if freshness_status == "stale":
        return LABEL_STALE
    if (source_class == "unknown" or freshness_status == "unknown") and credibility_score < DISPLAY_UNKNOWN_BELOW:
        return LABEL_UNKNOWN
    if credibility_score < DISPLAY_UNKNOWN_BELOW or (review_status == "needs_review" and trust_status != "conflict"):
        return LABEL_CHECK
    return LABEL_OK
