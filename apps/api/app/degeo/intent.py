"""IntentGEO P/Q labels as analysis/eval dimensions only. No AMO training.

Lei et al., IntentGEO, arXiv:2611.04225. P = need specificity, Q = decision
progression. Independent rule mapping from 见引 question_type + slots.
"""

from __future__ import annotations

import re

from app.degeo.labels import GAP_LABELS

P_VALUES = ("P1", "P2", "P3", "P4", "P5")
Q_VALUES = ("Q1", "Q2", "Q3", "Q4", "Q5")

UNIQUE_BEST = re.compile(r"最(好|佳|值得)|唯一|首选|哪一家最好|哪家最好")

_ = GAP_LABELS  # keep import used for package cohesion in tests that import both


def label_intent(
    question_type: str,
    text: str = "",
    product: str = "",
    location: str = "",
    audience: str = "",
    include_brand_name: bool = False,
) -> dict[str, str]:
    slots = sum(1 for item in (product, location, audience) if (item or "").strip())
    unique = bool(UNIQUE_BEST.search(text or ""))
    kind = (question_type or "").strip()

    if kind == "industry_rec" and slots == 0:
        p = "P1"
    elif kind in {"industry_rec", "geo_rec"} and slots <= 1:
        p = "P2"
    elif kind == "product_rec" or (kind in {"industry_rec", "geo_rec"} and slots >= 2):
        p = "P3"
    elif kind in {"competitor", "brand"} or include_brand_name:
        p = "P4"
    elif kind == "decision" and (slots >= 2 or unique):
        p = "P5"
    elif kind == "decision":
        p = "P4"
    else:
        p = "P3" if slots else "P2"

    if kind == "industry_rec":
        q = "Q1"
    elif kind == "competitor":
        q = "Q2"
    elif kind in {"geo_rec", "product_rec", "brand"}:
        q = "Q3"
    elif kind == "decision" and unique:
        q = "Q5"
    elif kind == "decision":
        q = "Q4"
    else:
        q = "Q3"

    return {
        "intent_p": p,
        "intent_q": q,
        "intent_note": "评测轴，不是改写策略，未训练 AMO。",
    }
