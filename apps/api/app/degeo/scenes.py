"""Merchant-facing scene labels. Independent of IntentGEO P/Q.

P/Q stay research-only. Fact questions (phone, price, year, products) must not
inherit a decision-stage P4/Q4 just because the monitor type is `decision`.
"""

from __future__ import annotations

from dataclasses import dataclass

SCENES = (
    "品牌了解",
    "产品了解",
    "产品选购",
    "属性与功能需求",
    "价格与预算",
    "地域推荐",
    "品牌对比",
    "售后与联系方式",
    "加盟合作",
    "其他需求",
)

# Ordered: contact before products so 「服务热线」 is not kind=products.
_SCENE_RULES: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("contact", "售后与联系方式", "attribute", ("热线", "客服电话", "服务热线", "联系方式", "怎么联系", "电话", "邮箱", "400")),
    ("price", "价格与预算", "attribute", ("价格", "多少钱", "参考价", "报价", "费用", "预算", "单价")),
    ("franchise", "加盟合作", "relation", ("加盟", "招商", "如何加盟", "怎样加盟", "合作政策", "合伙人")),
    ("hours", "属性与功能需求", "attribute", ("营业时间", "几点营业", "几点开门", "上班时间")),
    ("address", "地域推荐", "attribute", ("地址", "在哪", "位置", "怎么走", "位于")),
    ("history", "品牌了解", "attribute", ("创立", "成立", "哪一年", "创始", "创办于", "成立于")),
    ("compare", "品牌对比", "entity", ("对比", "和谁比", "竞品", "哪个好", "相比", "vs")),
    ("purchase", "产品选购", "entity", ("怎么选", "选购", "哪款适合", "推荐哪款", "买哪个")),
    ("products", "产品了解", "entity", ("主要产品", "有哪些产品", "产品有哪些", "卖什么", "产品线", "系列", "都卖", "畅销", "爆款")),
    ("geo", "地域推荐", "entity", ("附近", "周边", "哪家", "哪里有")),
    ("brand", "品牌了解", "entity", ("品牌介绍", "简介", "品牌理念", "关于我们")),
)

FACT_KINDS = frozenset({"contact", "price", "hours", "address", "history", "products", "franchise"})

_SCENE_PQ = {
    "品牌了解": ("P2", "Q3"),
    "产品了解": ("P2", "Q3"),
    "产品选购": ("P3", "Q3"),
    "属性与功能需求": ("P3", "Q3"),
    "价格与预算": ("P3", "Q3"),
    "地域推荐": ("P2", "Q3"),
    "品牌对比": ("P4", "Q2"),
    "售后与联系方式": ("P2", "Q3"),
    "加盟合作": ("P3", "Q3"),
    "其他需求": ("", ""),
}


@dataclass(frozen=True)
class Scene:
    kind: str
    label: str
    category: str
    requires_fact: bool


def detect_scene(text: str, question_type: str = "") -> Scene:
    folded = (text or "").casefold()
    for kind, label, category, cues in _SCENE_RULES:
        if any(cue.casefold() in folded for cue in cues):
            return Scene(kind=kind, label=label, category=category, requires_fact=kind in FACT_KINDS)
    kind_map = {
        "industry_rec": ("brand", "品牌了解", "entity"),
        "geo_rec": ("geo", "地域推荐", "entity"),
        "product_rec": ("products", "产品了解", "entity"),
        "competitor": ("compare", "品牌对比", "entity"),
        "brand": ("brand", "品牌了解", "entity"),
        "decision": ("other", "其他需求", "other"),
    }
    mapped = kind_map.get(question_type or "")
    if mapped:
        kind, label, category = mapped
        return Scene(kind=kind, label=label, category=category, requires_fact=kind in FACT_KINDS)
    return Scene(kind="other", label="其他需求", category="other", requires_fact=False)


def scene_pq(scene: Scene) -> tuple[str, str] | None:
    pair = _SCENE_PQ.get(scene.label)
    if not pair or not pair[0]:
        return None
    if scene.kind in FACT_KINDS:
        return pair
    return pair
