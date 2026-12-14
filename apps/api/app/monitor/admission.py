"""Knowledge admission by use. Never batch-confirm pending items."""

from __future__ import annotations

from typing import Any

HIGH_TRUST = 50
OFFICIAL_SOURCES = {"official_site", "same_brand_host"}
TIER_LABELS = {
    1: "confirmed_fact",
    2: "official_unconfirmed",
    3: "weak_or_conflict",
    4: "rejected",
}


def admission_tier(item: Any) -> int:
    """1 confirmed fact; 2 official high-trust unconfirmed (profile/drafts only); 3 weak; 4 rejected."""
    status = str(getattr(item, "review_status", "") or "")
    if status == "rejected":
        return 4
    conflict = bool(getattr(item, "conflict_group_id", None)) or str(getattr(item, "trust_status", "") or "") == "conflict"
    stale = str(getattr(item, "freshness_status", "") or "") == "stale"
    source = str(getattr(item, "source_class", "") or "")
    score = int(getattr(item, "credibility_score", 0) or 0)
    evidence = str(getattr(item, "evidence", "") or "")
    if status == "confirmed" and not conflict and not stale:
        return 1
    if (
        status in {"pending", "needs_review"}
        and source in OFFICIAL_SOURCES
        and score >= HIGH_TRUST
        and len(evidence.strip()) >= 8
        and not conflict
        and not stale
    ):
        return 2
    return 3


def admission_label(tier: int) -> str:
    return TIER_LABELS.get(tier, "weak_or_conflict")


def may_use_for_profile(item: Any) -> bool:
    return admission_tier(item) in {1, 2}


def may_use_as_fact(item: Any) -> bool:
    return admission_tier(item) == 1
