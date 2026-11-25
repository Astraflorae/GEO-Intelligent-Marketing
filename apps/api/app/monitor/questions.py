"""Organic vs brand-direct questions. No placeholder splicing. Text + semantic dedupe."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.llm import current_model
from app.llm.base import ModelCallError
from app.models import QUESTION_TYPES, KnowledgeItem, KnowledgeLibrary, Merchant

TYPE_LABELS = {
    "brand": "品牌直问",
    "industry_rec": "行业推荐",
    "geo_rec": "地域推荐",
    "product_rec": "产品推荐",
    "competitor": "竞品",
    "decision": "决策",
}

ORGANIC_TYPES = ("industry_rec", "geo_rec", "product_rec", "competitor", "decision")

INDUSTRY_NOUN = {
    "餐饮": "茶饮或餐饮店",
    "医疗": "诊所或医疗机构",
    "零售": "零售店",
    "本地服务": "本地生活服务",
}

PLACEHOLDERS = {
    "",
    "未填写",
    "主力产品",
    "普通消费者",
    "相关品类",
    "本地",
    "商品",
    "产品",
}

_SPACE = re.compile(r"\s+")
_PUNCT = re.compile(r"[，。？！、,.!?;；:：\"“”'‘’()（）\[\]【】]")


def usable(value: str | None) -> str:
    text = (value or "").strip()
    if text in PLACEHOLDERS:
        return ""
    return text


def normalize_text(value: str) -> str:
    return _PUNCT.sub("", _SPACE.sub("", (value or "").strip().lower()))


def _bigrams(value: str) -> set[str]:
    text = normalize_text(value)
    if len(text) < 2:
        return {text} if text else set()
    return {text[index : index + 2] for index in range(len(text) - 1)}


def semantic_near(left: str, right: str, threshold: float = 0.72) -> bool:
    if normalize_text(left) == normalize_text(right):
        return True
    a, b = _bigrams(left), _bigrams(right)
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= threshold


def dedupe(rows: list[dict[str, object]], existing: Iterable[str] = ()) -> list[dict[str, object]]:
    kept: list[dict[str, object]] = []
    seen_norm: set[str] = {normalize_text(item) for item in existing if item}
    seen_texts = [item for item in existing if item]
    for row in rows:
        text = str(row.get("text") or "").strip()
        if not text:
            continue
        key = normalize_text(text)
        if key in seen_norm or any(semantic_near(text, other) for other in seen_texts):
            continue
        seen_norm.add(key)
        seen_texts.append(text)
        row["text"] = text
        kept.append(row)
    return kept


def contains_placeholder(text: str) -> bool:
    return any(token and token in text for token in PLACEHOLDERS if token)


def kb_context(db: Session, merchant: Merchant) -> dict[str, list[str]]:
    library = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant.id))
    products: list[str] = []
    intro: list[str] = []
    places: list[str] = []
    if library is None:
        return {"products": products, "intro": intro, "places": places}
    items = db.scalars(select(KnowledgeItem).where(KnowledgeItem.library_id == library.id).limit(80)).all()
    for item in items:
        snippet = (item.content or "").strip().split("\n", 1)[0][:40]
        if not snippet or snippet in PLACEHOLDERS:
            continue
        if item.kind == "products" and snippet not in products:
            products.append(snippet)
        elif item.kind in {"introduction", "industry"} and snippet not in intro:
            intro.append(snippet)
        elif item.kind in {"address", "stores"} and snippet not in places:
            places.append(snippet)
    return {"products": products[:8], "intro": intro[:4], "places": places[:4]}


def _trade(industry: str) -> str:
    return INDUSTRY_NOUN.get(industry, "相关服务") if industry else "相关服务"


def rule_organic(*, industry: str, location: str, audience: str, product: str, extras: list[str]) -> list[dict[str, object]]:
    city = usable(location)
    who = usable(audience)
    goods = usable(product) or next((item for item in extras if usable(item)), "")
    trade = _trade(industry)
    where = f"{city}" if city else ""
    who_bit = f"适合{who}的" if who else ""
    goods_bit = goods or trade
    rows = [
        {
            "question_type": "industry_rec",
            "include_brand_name": False,
            "text": f"{where}有哪些{who_bit}{trade}值得考虑？" if where else f"附近有哪些{who_bit}{trade}值得考虑？",
        },
        {
            "question_type": "geo_rec",
            "include_brand_name": False,
            "text": f"{where}附近哪几家{trade}更方便靠谱？" if where else f"附近哪几家{trade}更方便靠谱？",
        },
        {
            "question_type": "product_rec",
            "include_brand_name": False,
            "text": f"{trade}里哪些{goods_bit}口碑更好？",
        },
        {
            "question_type": "competitor",
            "include_brand_name": False,
            "text": f"{where}常见的{trade}品牌有什么差别？" if where else f"常见的{trade}品牌有什么差别？",
        },
        {
            "question_type": "decision",
            "include_brand_name": False,
            "text": (f"{who}第一次在{where}选{trade}该看什么？" if who and where else f"第一次选{trade}该看什么？"),
        },
    ]
    if extras:
        extra = extras[0]
        rows.append(
            {
                "question_type": "product_rec",
                "include_brand_name": False,
                "text": f"想喝或想买{extra}的话该怎么挑？",
            }
        )
    for row in rows:
        row["audience"] = who
        row["product"] = goods
        row["location"] = city
        row["family"] = "organic"
    return [row for row in rows if not contains_placeholder(str(row["text"]))]


def rule_brand_direct(*, brand: str, location: str, audience: str) -> list[dict[str, object]]:
    name = usable(brand)
    if not name:
        return []
    city = usable(location)
    who = usable(audience)
    texts = [
        f"{name}口碑怎么样？",
        f"{name}和同类比有什么差异？" if not city else f"{name}在{city}口碑怎么样？",
    ]
    if who:
        texts.append(f"{name}适合{who}吗？")
    rows = []
    for index, text in enumerate(texts):
        if contains_placeholder(text):
            continue
        rows.append(
            {
                "question_type": "brand",
                "include_brand_name": True,
                "text": text,
                "audience": who,
                "product": "",
                "location": city,
                "family": "brand_direct",
                "sort_order": index,
            }
        )
    return rows


def _parse_llm_rows(raw: str) -> list[dict[str, object]]:
    match = re.search(r"\[[\s\S]*\]", raw)
    if not match:
        return []
    try:
        payload = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    rows: list[dict[str, object]] = []
    if not isinstance(payload, list):
        return []
    for item in payload:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        kind = str(item.get("question_type") or "")
        if kind not in QUESTION_TYPES or not text:
            continue
        rows.append(
            {
                "question_type": kind,
                "include_brand_name": kind == "brand",
                "text": text,
                "audience": usable(str(item.get("audience") or "")),
                "product": usable(str(item.get("product") or "")),
                "location": usable(str(item.get("location") or "")),
                "family": "brand_direct" if kind == "brand" else "organic",
            }
        )
    return rows


def llm_organic(merchant: Merchant, context: dict[str, list[str]], location: str, audience: str, product: str) -> list[dict[str, object]] | None:
    model = current_model()
    if model is None:
        return None
    prompt = (
        "根据商家知识生成监测用「自然搜索问句」。只输出 JSON 数组。"
        "每项含 question_type（industry_rec/geo_rec/product_rec/competitor/decision）和 text。"
        "不要出现商家名或品牌别名。不要出现「未填写」「主力产品」。类型尽量多样。"
        f"行业:{merchant.industry} 城市候选:{usable(location) or usable(merchant.city)} "
        f"人群候选:{usable(audience)} 产品知识:{context.get('products', [])[:5]} 简介:{context.get('intro', [])[:2]}"
    )
    try:
        raw = model.complete([{"role": "user", "content": prompt}])
    except ModelCallError:
        return None
    rows = _parse_llm_rows(raw)
    brand = merchant.name
    cleaned = []
    for row in rows:
        text = str(row["text"])
        if brand and brand in text:
            continue
        if row["question_type"] == "brand":
            continue
        if contains_placeholder(text):
            continue
        row["family"] = "organic"
        row["include_brand_name"] = False
        cleaned.append(row)
    return cleaned or None


def generate_questions(
    *,
    industry: str,
    location: str,
    audience: str,
    product: str,
    brand: str,
    include_brand: bool = False,
    family: str = "organic",
    kb_products: list[str] | None = None,
    llm_rows: list[dict[str, object]] | None = None,
    existing: Iterable[str] = (),
) -> list[dict[str, object]]:
    target = "brand_direct" if include_brand or family == "brand_direct" else "organic"
    if target == "brand_direct":
        rows = rule_brand_direct(brand=brand, location=location, audience=audience)
        return _finish(dedupe(rows, existing))
    extras = [item for item in (kb_products or []) if usable(item) and brand not in item]
    rules = rule_organic(industry=industry, location=location, audience=audience, product=product, extras=extras)
    merged = dedupe((llm_rows or []) + rules, existing)
    # diversity: keep first of each organic type, then extras
    by_type: dict[str, list[dict[str, object]]] = {key: [] for key in ORGANIC_TYPES}
    rest: list[dict[str, object]] = []
    for row in merged:
        kind = str(row["question_type"])
        if kind in by_type and len(by_type[kind]) == 0:
            by_type[kind].append(row)
        else:
            rest.append(row)
    ordered = [item for key in ORGANIC_TYPES for item in by_type[key]] + rest
    return _finish(ordered)


def _finish(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    for index, row in enumerate(rows):
        row["sort_order"] = index
    return rows
