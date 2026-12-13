"""Type-specific fact support. Theme-related lexical match is not a fact.

Phone / price / year / hours / address / products / franchise / reputation
checks run on the evidence excerpt, not on the dual-match score.

Three layers, kept distinct:
- related: topic overlap (caller may also use match score)
- supports_fact: type-specific interpretable fact
- sufficient: can actually answer the asked question (region-bound when asked)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.degeo.scenes import Scene

PHONE_RE = re.compile(
    r"(?:400[-\s]?\d{3}[-\s]?\d{3,4}|800[-\s]?\d{3}[-\s]?\d{4}|1[3-9]\d{9}|0\d{2,3}-?\d{7,8}|\d{3,4}[-\s]\d{7,8})"
)
PRICE_RE = re.compile(r"(?:¥|￥|RMB|\$)\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*元|[一二三四五六七八九十百千万两]+\s*元")
YEAR_RE = re.compile(r"(?:19|20)\d{2}\s*年|(?:创立|成立|创办|始创).{0,8}(?:19|20)\d{2}")
HOURS_RE = re.compile(r"\d{1,2}\s*[:：点]\s*\d{0,2}\s*[-~—至到]\s*\d{1,2}\s*[:：点]\s*\d{0,2}|营业时间")
ADDRESS_RE = re.compile(r"[省市县区].{0,24}[路街道号巷镇乡]|位于.{2,24}")
PRODUCT_NAME_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]{2,12}(?:插座|开关|转换器|数据线|充电器|茶|饮|套餐|系列|插座)")
FRANCHISE_RE = re.compile(r"加盟|招商|合作政策|加盟费|特许")

_GENERIC_PRODUCT_CUES = ("产品", "系列", "型号", "品类", "插座", "开关", "茶饮", "商品")

CONSUMER_REPUTATION_RE = re.compile(
    r"用户.{0,8}(评价|反馈|说|认为)|消费者.{0,8}(评价|反馈|口碑)|买家|顾客反馈|网友|"
    r"好评率|差评|评分|星级|回头客|真实评价|口碑好|口碑差|当地用户|门店口碑|第三方.{0,6}评价"
)
SELF_DESCRIPTION_RE = re.compile(
    r"关于我们|公司简介|企业简介|企业文化|品牌文化|品牌理念|公司文化|"
    r"员工人数|员工总数|就业岗位|员工\s*\d+|海外渠道|海外市场|销售网络|"
    r"销售代理|拓展到海外|集团介绍|企业介绍|公司介绍|主营业务"
)
AWARD_ONLY_RE = re.compile(r"荣誉|奖项|荣获|获奖|认证|称号|表彰|榜单|百强|模范集体|突出贡献|大奖")
BRAND_CULTURE_KIND = frozenset({"brand_name", "brand", "honors", "history", "about"})

_CORP_STRIP = ("股份有限公司", "有限责任公司", "有限公司", "集团", "股份")

RETAIL_ASK_RE = re.compile(r"零售店")
RETAIL_EVIDENCE_RE = re.compile(r"门店|旗舰店|专卖店|商场|超市|便利店|经销商|授权店|分店|营业地址")
COMPARE_ASK_RE = re.compile(r"差别|对比|相比|和谁比|有什么不同")
CRITERIA_ASK_RE = re.compile(r"第一次选|该看什么|怎么选|选购要点")
CRITERIA_EVIDENCE_RE = re.compile(r"选购|标准|注意|看什么|要点|清单|维度")


def claim_class(question: str, scene_kind: str = "") -> str:
    text = question or ""
    if scene_kind in {"products", "contact", "price", "hours", "address", "franchise"}:
        return scene_kind
    if scene_kind == "reputation" or "口碑" in text or "风评" in text:
        return "reputation"
    if RETAIL_ASK_RE.search(text):
        if COMPARE_ASK_RE.search(text):
            return "retail_compare"
        if CRITERIA_ASK_RE.search(text):
            return "retail_criteria"
        return "retail_store"
    if COMPARE_ASK_RE.search(text):
        return "compare"
    if CRITERIA_ASK_RE.search(text):
        return "criteria"
    return scene_kind or "other"


def claim_requires_support(question: str, scene_kind: str = "") -> bool:
    klass = claim_class(question, scene_kind)
    return klass in {"reputation", "retail_store", "retail_compare", "retail_criteria", "compare", "criteria"} or scene_kind in {
        "contact",
        "price",
        "hours",
        "address",
        "history",
        "products",
        "franchise",
        "reputation",
    }


@dataclass
class EvidenceLayers:
    related: bool = False
    supports_fact: bool = False
    sufficient: bool = False
    reject_reasons: list[str] = field(default_factory=list)
    region_required: str = ""
    region_matched: bool = False
    duplicate: bool = False
    claim_class: str = ""


def fact_hits(kind: str, text: str) -> list[str]:
    blob = text or ""
    if kind == "contact":
        return [match.group(0) for match in PHONE_RE.finditer(blob)]
    if kind == "price":
        return [match.group(0) for match in PRICE_RE.finditer(blob)]
    if kind == "history":
        return [match.group(0) for match in YEAR_RE.finditer(blob)]
    if kind == "hours":
        return [match.group(0) for match in HOURS_RE.finditer(blob)]
    if kind == "address":
        return [match.group(0) for match in ADDRESS_RE.finditer(blob)]
    if kind == "franchise":
        return [match.group(0) for match in FRANCHISE_RE.finditer(blob)]
    if kind == "products":
        names = [match.group(0) for match in PRODUCT_NAME_RE.finditer(blob)]
        if names:
            return names[:6]
        if any(cue in blob for cue in _GENERIC_PRODUCT_CUES) and "热线" not in blob and "客服" not in blob:
            return ["产品列举"]
        return []
    if kind == "reputation":
        return [match.group(0) for match in CONSUMER_REPUTATION_RE.finditer(blob)]
    return []


def fact_supported(kind: str, text: str) -> bool:
    if not kind or kind == "other":
        return bool((text or "").strip())
    return bool(fact_hits(kind, text))


def _name_only(text: str, merchant_name: str) -> bool:
    blob = text or ""
    leftovers = blob
    for token in filter(None, [merchant_name, *(_CORP_STRIP)]):
        leftovers = leftovers.replace(token, "")
    compact = re.sub(r"[\s，。,.、；;：:（）()《》\-—]+", "", leftovers)
    return len(compact) < 4


def evaluate_layers(
    scene: Scene,
    text: str,
    *,
    question: str = "",
    merchant_name: str = "",
    item_kind: str = "",
    related: bool = False,
    duplicate: bool = False,
) -> EvidenceLayers:
    blob = text or ""
    layers = EvidenceLayers(
        related=bool(related or (blob.strip() and len(blob.strip()) >= 8)),
        region_required=scene.region or "",
        duplicate=duplicate,
    )
    if duplicate:
        layers.reject_reasons.append("与另一层重复，不另算独立证据")
        klass_early = claim_class(question or "", scene.kind)
        if scene.kind == "reputation" or klass_early.startswith("retail"):
            return layers
    if not blob.strip():
        layers.related = False
        return layers

    klass = claim_class(question or "", scene.kind)
    layers.claim_class = klass
    if klass.startswith("retail") or klass in {"compare", "criteria"}:
        if RETAIL_ASK_RE.search(question or "") and not RETAIL_EVIDENCE_RE.search(blob):
            layers.reject_reasons.append("问句要的是零售店/门店信息，摘录是企业或产品背景，不能当作门店名单或可靠度证据")
            layers.supports_fact = False
            layers.sufficient = False
            return layers
        if klass in {"retail_compare", "compare"} and not COMPARE_ASK_RE.search(blob):
            layers.reject_reasons.append("问句要的是对比，摘录没有可比对的零售品牌差别")
            layers.supports_fact = False
            layers.sufficient = False
            return layers
        if klass in {"retail_criteria", "criteria"} and not CRITERIA_EVIDENCE_RE.search(blob):
            layers.reject_reasons.append("问句要的是选购标准，摘录不是可执行的选择要点")
            layers.supports_fact = False
            layers.sufficient = False
            return layers

    if scene.kind == "reputation":
        consumer = bool(CONSUMER_REPUTATION_RE.search(blob))
        self_desc = bool(SELF_DESCRIPTION_RE.search(blob)) or item_kind in BRAND_CULTURE_KIND
        awards = bool(AWARD_ONLY_RE.search(blob))
        name_only = _name_only(blob, merchant_name)
        region = scene.region or ""
        region_ok = (not region) or (region in blob)
        layers.region_matched = region_ok
        if name_only:
            layers.reject_reasons.append("只有品牌名，不是口碑证据")
        if self_desc and not consumer:
            layers.reject_reasons.append("公司自评/简介/人数/渠道/文化不能当作消费者口碑")
        if awards and not consumer:
            layers.reject_reasons.append("荣誉或奖项单独出现不是消费者口碑")
        if region and not region_ok:
            layers.reject_reasons.append(f"问的是{region}口碑，摘录未绑定该地域")
        if not consumer:
            if not layers.reject_reasons:
                layers.reject_reasons.append("没有可解释的消费者口碑表述")
            layers.supports_fact = False
            layers.sufficient = False
            return layers
        layers.supports_fact = True
        layers.sufficient = region_ok and not name_only
        if not layers.sufficient and not layers.reject_reasons:
            layers.reject_reasons.append("消费者口碑表述还不够回答该问句")
        return layers

    if not scene.requires_fact:
        ok = len(blob.strip()) >= 8
        layers.supports_fact = ok
        layers.sufficient = ok
        return layers

    hits = fact_hits(scene.kind, blob)
    layers.supports_fact = bool(hits)
    layers.sufficient = bool(hits)
    if not hits:
        layers.reject_reasons.append("摘录里没有该类型可核对事实")
    return layers


def scene_fact_supported(scene: Scene, text: str) -> bool:
    layers = evaluate_layers(scene, text)
    if scene.kind == "reputation" or layers.claim_class.startswith("retail"):
        return layers.sufficient
    if not scene.requires_fact:
        return bool((text or "").strip()) and len((text or "").strip()) >= 8
    return fact_supported(scene.kind, text)


def excerpt_window(text: str, limit: int = 180) -> str:
    return " ".join((text or "").split())[:limit]
