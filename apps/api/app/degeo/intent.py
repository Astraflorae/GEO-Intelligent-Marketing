"""IntentGEO P/Q labels as analysis/eval dimensions only. No AMO training.

Lei et al., IntentGEO, arXiv:2611.04225. P = need specificity, Q = decision
progression. Independent rule mapping from 见引 question_type + slots.
Fact scenes (phone / price / year / products) do not inherit P4/Q4.
"""

from __future__ import annotations

import re

from app.degeo.labels import GAP_LABELS
from app.degeo.scenes import FACT_KINDS, Scene, detect_scene, scene_pq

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
    scene = detect_scene(text, question_type)
    slots = sum(1 for item in (product, location, audience) if (item or "").strip())
    unique = bool(UNIQUE_BEST.search(text or ""))
    kind = (question_type or "").strip()

    mapped = scene_pq(scene) if scene.kind in FACT_KINDS or scene.label != "其他需求" else None
    if scene.kind in FACT_KINDS:
        p, q = mapped or ("P2", "Q3")
    elif kind == "industry_rec" and slots == 0:
        p, q = "P1", "Q1"
    elif kind in {"industry_rec", "geo_rec"} and slots <= 1:
        p = "P2"
        q = "Q1" if kind == "industry_rec" else "Q3"
    elif kind == "product_rec" or (kind in {"industry_rec", "geo_rec"} and slots >= 2):
        p, q = "P3", "Q3"
    elif kind in {"competitor"} or (kind == "brand" or include_brand_name):
        p, q = "P4", "Q2" if kind == "competitor" else "Q3"
    elif kind == "decision" and (slots >= 2 or unique):
        p, q = "P5", "Q5"
    elif kind == "decision":
        p, q = "P4", "Q4"
    else:
        p = "P3" if slots else "P2"
        q = "Q3"
        if mapped:
            p, q = mapped

    if scene.kind in FACT_KINDS and p in {"P4", "P5"}:
        p, q = mapped or ("P2", "Q3")

    return {
        "intent_p": p,
        "intent_q": q,
        "intent_note": "评测轴，不是改写策略，未训练 AMO。商家默认界面不展示。",
        "scene": scene.label,
        "scene_kind": scene.kind,
        "scene_category": scene.category,
        "requires_fact": "true" if scene.requires_fact else "false",
    }


def scene_of(text: str, question_type: str = "") -> Scene:
    return detect_scene(text, question_type)
