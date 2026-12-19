"""Organic vs brand-direct questions. No placeholder splicing. Text + semantic dedupe."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from unicodedata import normalize

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.llm import current_model
from app.llm.base import ModelCallError
from app.models import QUESTION_TYPES, KnowledgeItem, KnowledgeLibrary, Merchant
from app.monitor.paired_mentions import contains_name

TYPE_LABELS = {
    "brand": "品牌直问",
    "industry_rec": "行业推荐",
    "geo_rec": "地域推荐",
    "product_rec": "产品推荐",
    "competitor": "竞品",
    "decision": "决策",
}

ORGANIC_TYPES = ("industry_rec", "geo_rec", "product_rec", "competitor", "decision")

_TEMPLATE_MARKERS = {"未填写", "主力产品", "普通消费者", "相关品类"}
PLACEHOLDERS = {
    *_TEMPLATE_MARKERS,
    "",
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
    # A bare field value is not a category. The same noun is normal in a
    # complete question such as "型号 M185 对应什么产品？".
    return normalize_text(text) in PLACEHOLDERS or any(token in text for token in _TEMPLATE_MARKERS)


_MODEL = re.compile(r"(?<![a-z0-9])[a-z]+(?:-[a-z]*)?\d+[\da-z-]*(?![a-z0-9])", re.I)
_MOUSE = re.compile(r"鼠标|\b(?:mouse|mice)\b", re.ASCII)
_ACCESSORY = re.compile(r"(?:鼠标|mouse|mice)\s*(?:的)?(?:垫|脚贴|收纳包|接收器|配件|保护套|pad|case|receiver)")
_MOUSE_ACTIVITIES = {"办公", "日常办公", "居家办公", "出差", "通勤", "上课", "游戏", "办公和学习"}
_MOUSE_NEGATED = re.compile(r"并非|不是|不含|不支持|不提供|不销售|停售|不卖|无货|不再出售")


def excluded_mouse_label(label: str) -> bool:
    """Do not fall back to a positive entity key for a negated product title."""
    text = normalize("NFKC", label).casefold()
    return bool(_MOUSE.search(text) and _MOUSE_NEGATED.search(text) and not mouse_category(text))


def mouse_category(label: str) -> str:
    """Extract a category from a product label, never from FAQ or brand context."""
    text = normalize("NFKC", label).casefold()
    if not _MOUSE.search(text) or _ACCESSORY.search(text):
        return ""
    parts = [part for part in re.split(r"[，。；、,;/\n]|和|与|以及", text) if _MOUSE.search(part)]
    direct = " ".join(parts)
    if _MOUSE_NEGATED.search(direct):
        return ""
    wireless = re.search(r"无线|蓝牙|wireless|bluetooth|2\.4\s*g", direct)
    if re.search(r"有线|(?<![a-z])wired\b", direct):
        return "鼠标" if wireless else "有线鼠标"
    if wireless:
        return "无线鼠标"
    return "鼠标"


def organic_product(product: str, alternatives: list[str], names: list[str]) -> str:
    """Never use a brand or a model number as the sole category in a discovery query."""
    for candidate in ([product] if usable(product) else alternatives):
        label = usable(candidate)
        if not label or contains_placeholder(label):
            continue
        category = mouse_category(label)
        if category:
            return category
        if excluded_mouse_label(label):
            continue
        bare = re.sub(r"^(?:产品|商品)?型号\s*(?:是|为|:)?\s*", "", normalize("NFKC", label))
        if contains_name(label, names) or _MODEL.fullmatch(bare.strip(" 。")):
            continue
        return label
    return ""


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


GENERIC_OBJECTS = ("选择", "选购", "东西", "相关品类")
VAGUE_MARKERS = (
    "有哪些选择值得考虑",
    "哪几家选择更方便靠谱",
    "选购该看什么",
    "有哪些选择",
    "哪几家选择",
)


def is_vague_question(text: str, product: str = "") -> bool:
    """True when the ask has no explicit object or category. Not a site/extract task."""
    blob = (text or "").strip()
    goods = usable(product)
    if not blob:
        return True
    if any(marker in blob for marker in VAGUE_MARKERS):
        return True
    if not goods and any(token in blob for token in GENERIC_OBJECTS) and "哪些" in blob:
        return True
    return False


def quality_ok(row: dict[str, object]) -> bool:
    text = str(row.get("text") or "")
    product = str(row.get("product") or "")
    if is_vague_question(text, product):
        return False
    if contains_placeholder(text):
        return False
    if any(token in text for token in GENERIC_OBJECTS) and not usable(product):
        return False
    return True


def _eval_kind(question_type: str, include_brand: bool, text: str) -> str:
    if question_type == "competitor":
        return "compare"
    if question_type == "brand" or include_brand:
        if any(token in text for token in ("口碑", "评价", "风评", "投诉", "怎么样")):
            return "reputation"
        return "brand_fact"
    return "organic"


def _row(
    *,
    question_type: str,
    text: str,
    include_brand: bool,
    audience: str,
    product: str,
    location: str,
    rationale: str,
    evidence_item_ids: list[str] | None = None,
) -> dict[str, object]:
    family = "brand_direct" if include_brand or question_type == "brand" else "organic"
    return {
        "question_type": question_type,
        "include_brand_name": include_brand,
        "text": text,
        "audience": audience,
        "product": product,
        "location": location,
        "family": family,
        "eval_kind": _eval_kind(question_type, include_brand, text),
        "rationale": rationale,
        "evidence": {"item_ids": evidence_item_ids or []},
    }


def _demand_domain(product: str, scenes: list[str] | None = None) -> str:
    """Infer consumer demand from materials. Never hardcode a merchant name."""
    if mouse_category(product):
        return "mouse"
    blob = f"{usable(product)} {' '.join(usable(item) for item in (scenes or []))}"
    electrical = ("插座", "开关", "电工", "电路", "转换器", "排插", "电线", "断路器", "墙插")
    tea = ("茶", "咖啡", "饮", "奶茶", "果茶", "茶席", "茶点", "烘焙", "甜品")
    if any(token in blob for token in electrical):
        return "electrical"
    if any(token in blob for token in tea):
        return "beverage"
    return "generic"


def _organic_frames(*, goods: str, city: str, who: str, scene: str, domain: str) -> dict[str, str]:
    who_bit = f"适合{who}的" if who else ""
    if domain == "mouse":
        return {
            "industry_rec": f"有哪些{who_bit}{goods}值得考虑？",
            "geo_rec": f"{city}哪里能试用或购买{goods}？",
            "product_rec": f"{scene}时用哪款{goods}比较合适？" if scene else f"想长时间使用，哪些{goods}握起来比较舒适？",
            "competitor": f"不同品牌的{goods}在连接方式和握感上有什么差别？",
            "decision": f"买{goods}前，怎么确认它能和我的电脑连接？",
        }
    if domain == "electrical":
        return {
            "industry_rec": f"家庭用电场景里哪些{who_bit}{goods}更稳妥？",
            "geo_rec": f"{city}做电路改造时去哪买{goods}更方便？" if city else f"做电路改造时去哪买{goods}更方便？",
            "product_rec": f"{scene}时{goods}该看哪些公开参数？" if scene else f"家用{goods}选购该核对哪些公开参数？",
            "competitor": f"常见{goods}在安装和安全说明上有什么差别？",
            "decision": f"{who}第一次给家里换{goods}该核对什么？" if who else f"第一次给家里换{goods}该核对什么？",
        }
    if domain == "beverage":
        return {
            "industry_rec": f"想喝{who_bit}{goods}时有哪些口味或茶底值得考虑？" if "茶" in goods or "饮" in goods else f"想点{who_bit}{goods}时有哪些选择更对口？",
            "geo_rec": f"{city}附近哪家{goods}更方便？" if city else f"附近哪家{goods}更方便？",
            "product_rec": f"{scene}时点{goods}该怎么选？" if scene else f"点{goods}时该看配料还是茶底？",
            "competitor": f"不同品牌的{goods}在茶底和配料上有什么差别？",
            "decision": f"{who}第一次点{goods}该看什么？" if who else f"第一次点{goods}该看什么？",
        }
    return {
        "industry_rec": f"{city}有哪些{who_bit}{goods}值得考虑？" if city else f"有哪些{who_bit}{goods}值得考虑？",
        "geo_rec": f"{city}附近哪几家{goods}更方便靠谱？" if city else f"附近哪几家{goods}更方便靠谱？",
        "product_rec": f"{scene}时哪些{goods}更合适？" if scene else f"哪些{goods}口碑更好？",
        "competitor": f"{city}常见的{goods}品牌有什么差别？" if city else f"常见的{goods}品牌有什么差别？",
        "decision": f"{who}第一次在{city}选{goods}该看什么？" if who and city else f"第一次选{goods}该看什么？",
    }


def rule_organic(
    *,
    industry: str,
    location: str,
    audience: str,
    product: str,
    extras: list[str],
    competitors: list[str] | None = None,
    scenes: list[str] | None = None,
    item_ids: list[str] | None = None,
) -> list[dict[str, object]]:
    """Build consumer questions from materials. Industry tags are never the noun."""
    _ = industry
    city = usable(location)
    who = usable(audience)
    goods = usable(product) or next((item for item in extras if usable(item)), "")
    names = [usable(item) for item in (competitors or []) if usable(item)]
    scene = usable((scenes or [""])[0] if scenes else "")
    ids = item_ids or []
    if not goods:
        return []
    domain = _demand_domain(goods, scenes)
    if domain == "mouse":
        # FAQ questions and descriptions are not safe sentence fragments.
        # Use only explicit activity labels. Never infer product capabilities.
        goods = mouse_category(goods)
        scene = next((item.strip() for item in scenes or [] if item.strip() in _MOUSE_ACTIVITIES), "")
    frames = _organic_frames(goods=goods, city=city, who=who, scene=scene, domain=domain)
    rows: list[dict[str, object]] = []
    rows.append(
        _row(
            question_type="industry_rec",
            text=frames["industry_rec"],
            include_brand=False,
            audience=who,
            product=goods,
            location=city,
            rationale="品类来自商家资料或人工填写，句式按消费需求分域，不是行业标签模板。",
            evidence_item_ids=ids,
        )
    )
    rows.append(
        _row(
            question_type="geo_rec",
            text=frames["geo_rec"],
            include_brand=False,
            audience=who,
            product=goods,
            location=city,
            rationale="地域问句使用材料中的地点与品类。",
            evidence_item_ids=ids,
        )
    )
    rows.append(
        _row(
            question_type="product_rec",
            text=frames["product_rec"],
            include_brand=False,
            audience=who,
            product=goods,
            location=city,
            rationale="产品问句只使用材料中的品类或场景，不编造型号参数。",
            evidence_item_ids=ids,
        )
    )
    if names:
        left, right = names[0], names[1] if len(names) > 1 else "同类"
        topic = goods or "产品"
        rows.append(
            _row(
                question_type="competitor",
                text=f"{left}和{right}在{topic}上有什么差别？",
                include_brand=False,
                audience=who,
                product=goods,
                location=city,
                rationale="对比对象来自商家已登记竞品，不编造份额。",
                evidence_item_ids=ids,
            )
        )
    else:
        rows.append(
            _row(
                question_type="competitor",
                text=frames["competitor"],
                include_brand=False,
                audience=who,
                product=goods,
                location=city,
                rationale="无登记竞品时只问品类差别，不点名未证实品牌。",
                evidence_item_ids=ids,
            )
        )
    rows.append(
        _row(
            question_type="decision",
            text=frames["decision"],
            include_brand=False,
            audience=who,
            product=goods,
            location=city,
            rationale="决策问句不写入未审核的认证、质保或评分。",
            evidence_item_ids=ids,
        )
    )
    return [row for row in rows if not contains_placeholder(str(row["text"])) and quality_ok(row)]


def rule_brand_direct(*, brand: str, location: str, audience: str, product: str = "", competitors: list[str] | None = None) -> list[dict[str, object]]:
    name = usable(brand)
    if not name:
        return []
    city = usable(location)
    who = usable(audience)
    goods = mouse_category(product) or usable(product)
    rows: list[dict[str, object]] = []
    fact = f"{name}主要提供哪些{goods}？" if goods else f"{name}公开资料里有哪些产品或服务说明？"
    rows.append(
        _row(
            question_type="brand",
            text=fact,
            include_brand=True,
            audience=who,
            product=goods,
            location=city,
            rationale="品牌事实题只问已公开说明，不编造规格认证。",
        )
    )
    reputation = f"{name}在{city}口碑怎么样？" if city else f"{name}口碑怎么样？"
    rows.append(
        _row(
            question_type="brand",
            text=reputation,
            include_brand=True,
            audience=who,
            product=goods,
            location=city,
            rationale="口碑题等待监测回答里的消费者证据；没有则无法判断。",
        )
    )
    names = [usable(item) for item in (competitors or []) if usable(item) and usable(item) != name]
    if names:
        other = names[0]
        rows.append(
            _row(
                question_type="competitor",
                text=f"{name}和{other}有什么差别？",
                include_brand=True,
                audience=who,
                product=goods,
                location=city,
                rationale="对比题使用已登记竞品。",
            )
        )
    if who:
        rows.append(
            _row(
                question_type="brand",
                text=f"{name}适合{who}吗？",
                include_brand=True,
                audience=who,
                product=goods,
                location=city,
                rationale="人群来自人工填写。",
            )
        )
    return [row for row in rows if not contains_placeholder(str(row["text"]))]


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
        "生成监测用「普通消费者会搜的问句」。只输出 JSON 数组。"
        "每项含 question_type（industry_rec/geo_rec/product_rec/competitor/decision）和 text。"
        "不要出现商家名、品牌别名或知识库原文。不要出现「未填写」「主力产品」。"
        f"行业:{merchant.industry} 城市候选:{usable(location) or usable(merchant.city)} "
        f"人群候选:{usable(audience)} 品类候选:{usable(product)}"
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
    competitors: list[str] | None = None,
    scenes: list[str] | None = None,
    item_ids: list[str] | None = None,
    aliases: list[str] | None = None,
) -> list[dict[str, object]]:
    target = "brand_direct" if include_brand or family == "brand_direct" else "organic"
    extras = [item for item in (kb_products or []) if usable(item)]
    goods = usable(product) or (extras[0] if extras else "")
    if target == "brand_direct":
        rows = rule_brand_direct(brand=brand, location=location, audience=audience, product=goods, competitors=competitors)
        return _finish(dedupe(rows, existing))
    # Organic text must not splice merchant KB snippets or the target brand.
    names = [usable(brand), *(aliases or [])]
    goods = organic_product(product, extras, names)
    if not goods:
        return []
    mouse = mouse_category(goods)
    rules = rule_organic(
        industry=industry,
        location=location,
        audience=audience,
        product=goods,
        extras=[],
        competitors=competitors,
        scenes=scenes,
        item_ids=item_ids,
    )
    cleaned_llm: list[dict[str, object]] = []
    for row in llm_rows or []:
        text = str(row.get("text") or "")
        if contains_placeholder(text):
            continue
        if mouse and mouse_category(text) != mouse:
            continue
        row = dict(row)
        if mouse:
            row["product"] = goods
        row["family"] = "organic"
        row["include_brand_name"] = False
        row.setdefault("eval_kind", _eval_kind(str(row.get("question_type") or ""), False, text))
        cleaned_llm.append(row)
    safe = []
    for row in cleaned_llm + rules:
        text = str(row["text"])
        if (brand and brand in text) or contains_name(text, names):
            continue
        if mouse and _MODEL.search(normalize("NFKC", text)):
            continue
        safe.append(row)
    merged = dedupe(safe, existing)
    by_type: dict[str, list[dict[str, object]]] = {key: [] for key in ORGANIC_TYPES}
    rest: list[dict[str, object]] = []
    for row in merged:
        if not quality_ok(row):
            continue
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
