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

from app.degeo import call_window, day_hours, dining_details, product_scope
from app.degeo.scenes import Scene, detail_kind
from app.degeo.product_scope import MODEL_RE, PRODUCT_NAME_RE, catalog_conflict, mouse_request, mouse_scope, product_claims
from app.degeo.requirements import family_fact
from app.knowledge.conflicts import _days, _periods

PHONE_RE = re.compile(
    r"(?:400[-\s]?\d{3}[-\s]?\d{3,4}|800[-\s]?\d{3}[-\s]?\d{4}|1[3-9]\d{9}|0\d{2,3}-?\d{7,8}|\d{3,4}[-\s]\d{7,8})"
)
PRICE_RE = re.compile(r"(?:¥|￥|RMB|\$)\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*元|[一二三四五六七八九十百千万两]+\s*元")
YEAR_RE = re.compile(r"(?:19|20)\d{2}年?[^。；]{0,10}(?:创立|成立|创办|始创)|(?:创立|成立|创办|始创)[^。；]{0,8}(?:19|20)\d{2}")
HOURS_RE = re.compile(r"\d{1,2}\s*[:：点]\s*\d{0,2}\s*[-~～–—至到]\s*\d{1,2}\s*[:：点]\s*\d{0,2}|24小时营业")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
_PURPOSES = {
    "reservation": r"预订|预定|预约|订座|订位|订桌|订台",
    "order": r"订餐|点餐|订饭",
    "delivery": r"外卖|配送",
    "franchise": r"加盟|招商",
    "recruitment": r"招聘|应聘",
    "service": r"客服|前台|服务热线",
    "complaint": r"投诉",
    "after_sales": r"售后|报修",
    "sales": r"售前|销售",
    "fax": r"传真",
}


def _contact_scope(question: str, text: str) -> bool:
    """Bind a requested purpose to a contact in the same clause, never a nearby label."""
    required = {key for key, pattern in _PURPOSES.items() if re.search(pattern, question)}
    if not required:
        return True
    if len(required) > 1 and not re.search("和|与|、|以及", question):
        required.discard("service")
    found = set()
    for sentence in re.split(r"[。；;\n]", text):
        for clause in re.split(r"[，,]", sentence):
            phone, mail = PHONE_RE.search(clause), EMAIL_RE.search(clause)
            if not (phone or mail) or ("邮箱" in question and not mail) or (
                    re.search("电话|热线|400", question) and not phone):
                continue
            if re.search("已停用|作废|已注销|已失效|暂停使用|请勿拨打", clause):
                continue
            named = {key for key, pattern in _PURPOSES.items() if re.search(pattern, clause)}
            # Generic customer-service queries may use an unqualified contact;
            # reservations, franchise inquiries etc. require a positive binding.
            if not named and not any(re.search(pattern, sentence) for pattern in _PURPOSES.values()):
                named = {"service"}
            for key in required & named:
                role = _PURPOSES[key]
                if re.search(rf"(?:不|勿|禁止|暂停|停止|仅限非)[^，,。；;]{{0,7}}(?:{role})"
                             rf"|(?:{role})(?:已|暂)?(?:停用|暂停|停止|不受理|不可用)", sentence):
                    continue
                found.add(key)
    return required <= found


def _schedule_scope(question: str, text: str) -> bool:
    """A day label applies only to its own interval, including a list of days."""
    requested, periods = _days(question), set(_periods(question))
    covered = set()
    for clause in re.split(r"[，,。；;\n]", text):
        last = 0
        for interval in HOURS_RE.finditer(clause):
            prefix = clause[last:interval.start()]
            last = interval.end()
            if not periods <= set(_periods(prefix)) or re.search(r"不营业|店休|休业|取号|配送|优惠", prefix):
                continue
            if not requested:
                return True
            covered.update(_days(prefix))
    return bool(requested) and requested <= covered


ADDRESS_RE = re.compile(r"(?:省|市|县|区|地址[:：]?|位于)[\u4e00-\u9fff\d]{2,20}(?:路|街|大道|巷|镇|乡|号楼)(?:\d+号)?")
PRODUCT_LIST_RE = re.compile(r"(?:产品|商品|主营|品类|茶饮)(?:包括|有|涵盖|：|:)([^。；]{2,60})")
FRANCHISE_RE = re.compile(r"(?:加盟|招商|合作政策|特许).{0,10}(?:条件|流程|万元|申请|授权)")

CONSUMER_REPUTATION_RE = re.compile(
    r"(?:用户|消费者|买家|顾客)[^。；]{0,10}(?:评价|反馈|表示|认为|投诉|反映|说)[^。；]{2,}"
    r"|(?:好评率|用户评分)\s*[:：]?\s*\d+(?:\.\d+)?\s*(?:%|分|星)"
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
        return [match.group(0) for pattern in (PHONE_RE, EMAIL_RE) for match in pattern.finditer(blob)]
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
        names = PRODUCT_NAME_RE.findall(blob)
        for listed in PRODUCT_LIST_RE.findall(blob):
            if re.search(r"[、与和]", listed):
                names.extend(re.split(r"[、与和]", listed))
        return names
    if kind == "reputation":
        return [match.group(0) for match in CONSUMER_REPUTATION_RE.finditer(blob)]
    return []


def fact_supported(kind: str, text: str) -> bool:
    return bool(fact_hits(kind, text))


def _name_only(text: str, merchant_name: str) -> bool:
    blob = text or ""
    leftovers = blob
    for token in filter(None, [merchant_name, *(_CORP_STRIP)]):
        leftovers = leftovers.replace(token, "")
    compact = re.sub(r"[\s，。,.、；;：:（）()《》\-—]+", "", leftovers)
    return len(compact) < 4


def _model_scope(text: str, model: str) -> str:
    """Keep neighbouring catalog products' parameters out of the requested SKU."""
    for fragment in re.split(r"[；。\n]|了解更多|查看详情", text):
        models = MODEL_RE.findall(fragment)
        if len(models) == 1 and models[0].casefold() == model.casefold():
            return fragment
    return ""


def model_product_claims(text: str, model: str) -> set[str]:
    """Positive model-to-product bindings only. Negations do not count as facts."""
    return product_claims(text, model)


def product_model_conflict(left: str, right: str, question: str) -> bool:
    return catalog_conflict(question, [left, right])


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
        related=related,
        region_required=scene.region or "",
        duplicate=duplicate,
    )
    if not blob.strip():
        layers.related = False
        return layers

    klass = claim_class(question or "", scene.kind)
    layers.claim_class = klass
    models = MODEL_RE.findall(question)
    for model in models:
        if model.casefold() not in {value.casefold() for value in MODEL_RE.findall(blob)}:
            layers.reject_reasons.append(f"未找到指定型号 {model}")
            return layers
    detail = detail_kind(question or "")
    if detail and detail == scene.kind:
        # A numeric substring, a product name or a hit for a neighbouring
        # attribute cannot substitute for a complete answer to this question.
        extract, reason = {
            "products": (product_scope.detail_values, "未核实指定鼠标型号与所问属性"),
            "hours": (day_hours.values, "没有覆盖所问日期的明确营业时刻"),
            "price": (dining_details.values, "未核实所问套餐、用餐人数和整套价格"),
            "contact": (dining_details.values, "未核实订座用途与电话号码的对应关系"),
        }[detail]
        if detail == "contact" and (query := call_window.request(question, merchant_name=merchant_name)):
            inspected = call_window.assess(query, blob)
            values = {inspected.value} if inspected.value else set()
            reason = inspected.reason
        else:
            values = extract(question, blob)
        if klass != scene.kind or re.search("推荐|值得买|适用场景|销量|畅销|认证|在售", question):
            layers.reject_reasons.append("单项属性不能回答附加条件或比较推荐问题")
        elif len(values) != 1:
            layers.reject_reasons.append(reason if not values else "同一条件下存在多个取值，需复核")
        else:
            layers.supports_fact = layers.sufficient = True
        return layers
    mouse = mouse_request(question) or (models and "鼠标" in blob)
    if mouse and scene.kind in {"products", "price", "reputation", "purchase", "compare"}:
        blob = mouse_scope(question, blob, scene.kind, PRICE_RE, CONSUMER_REPUTATION_RE)
        if not blob:
            layers.reject_reasons.append("未在同一产品说明中核实鼠标品类、型号与所问属性")
            return layers
    if klass.startswith("retail") or klass in {"compare", "criteria"}:
        if RETAIL_ASK_RE.search(question or "") and not RETAIL_EVIDENCE_RE.search(blob):
            layers.reject_reasons.append("问句要的是零售店/门店信息，摘录是企业或产品背景，不能当作门店名单或可靠度证据")
            layers.supports_fact = False
            layers.sufficient = False
            return layers
        if klass in {"retail_compare", "compare"} and not (COMPARE_ASK_RE.search(blob) and re.search(r"而|分别|相比", blob)):
            layers.reject_reasons.append("问句要的是对比，摘录没有可比对的零售品牌差别")
            layers.supports_fact = False
            layers.sufficient = False
            return layers
        if klass in {"retail_criteria", "criteria"} and not CRITERIA_EVIDENCE_RE.search(blob):
            layers.reject_reasons.append("问句要的是选购标准，摘录不是可执行的选择要点")
            layers.supports_fact = False
            layers.sufficient = False
            return layers
        if klass == "retail_store" and not any(
            ADDRESS_RE.search(part) and RETAIL_EVIDENCE_RE.search(part) for part in re.split(r"[。；\n]", blob)
        ):
            layers.reject_reasons.append("只有渠道或活动信息，缺少可核实的门店地址")
            return layers
        if klass == "retail_store" and re.search("靠谱|值得|推荐", question) and not CONSUMER_REPUTATION_RE.search(blob):
            layers.reject_reasons.append("门店信息不能证明可靠性或推荐理由")
            return layers
        layers.sufficient = layers.supports_fact = related
        return layers

    if scene.kind == "reputation":
        statements = [s for s in re.split(r"[。；\n]", blob)
                      if CONSUMER_REPUTATION_RE.search(s) and not re.search(r"员工|暂无|没有|未收集|未发现", s)]
        consumer = bool(statements) and item_kind not in BRAND_CULTURE_KIND
        self_desc = bool(SELF_DESCRIPTION_RE.search(blob)) or item_kind in BRAND_CULTURE_KIND
        awards = bool(AWARD_ONLY_RE.search(blob))
        name_only = _name_only(blob, merchant_name)
        region = scene.region or ""
        region_ok = (not region) or any(region in s for s in statements)
        layers.region_matched = region_ok
        if name_only:
            layers.reject_reasons.append("只有品牌名，不是口碑证据")
        if self_desc and not consumer:
            layers.reject_reasons.append("公司自评/简介/人数/渠道/文化不能当作消费者口碑")
        if awards and not consumer:
            layers.reject_reasons.append("荣誉或奖项单独出现不是消费者口碑")
        if region and not region_ok and (consumer or region not in blob):
            layers.reject_reasons.append(f"问的是{region}口碑，摘录未绑定该地域")
        if not consumer:
            if not layers.reject_reasons:
                layers.reject_reasons.append("没有可解释的消费者口碑表述")
            layers.supports_fact = False
            layers.sufficient = False
            return layers
        layers.supports_fact = True
        if re.search(r"过去|近\d+|最近|总体|普遍|更好", question):
            layers.reject_reasons.append("缺少与所问时段或总体范围相符的可比评价样本")
        if any(not any(product in s for s in statements) for product in PRODUCT_NAME_RE.findall(question)):
            layers.reject_reasons.append("没有与所问产品绑定的消费者反馈")
        layers.sufficient = region_ok and not layers.reject_reasons
        if not layers.sufficient and not layers.reject_reasons:
            layers.reject_reasons.append("消费者口碑表述还不够回答该问句")
        return layers

    if scene.kind in {"child_seat", "child_meal", "family"}:
        layers.supports_fact = layers.sufficient = family_fact(scene.kind, blob)
        if not layers.supports_fact:
            layers.reject_reasons.append("缺少明确提供所问儿童服务或设施的说明")
        return layers
    if not scene.requires_fact:
        ok = related and scene.kind == "brand" and bool(re.search("主营|创立于|成立于|专注于", blob)) and "推荐" not in question
        layers.supports_fact = ok
        layers.sufficient = ok
        if not ok:
            layers.reject_reasons.append("现有摘录不能直接回答该需求")
        return layers

    hits = fact_hits(scene.kind, blob)
    if scene.kind == "contact":
        if "邮箱" in question and not EMAIL_RE.search(blob):
            hits = []
        if re.search("电话|热线|400", question) and not PHONE_RE.search(blob):
            hits = []
        if hits and not _contact_scope(question, blob):
            hits = []
            layers.reject_reasons.append("联系方式未明确支持所问用途，或该用途已被排除")
    if (scene.kind == "hours" or re.search("营业时间|几点开门", question)) and not _schedule_scope(question, blob):
        hits = []
        layers.reject_reasons.append("没有覆盖所问日期的营业时段")
    if scene.kind == "price" and not related and not any(cue in blob for cue in ("价格", "参考价", "单价", "售价")):
        hits = []
    if scene.kind == "products" and models:
        hits = [model for model in models if model_product_claims(blob, model)]
    layers.supports_fact = bool(hits)
    if scene.kind == "products" and models and len(hits) != len(models):
        layers.reject_reasons.append("缺少可核对的型号与产品名称对应关系")
    if scene.kind in {"products", "price"}:
        for product in PRODUCT_NAME_RE.findall(question):
            if product not in blob:
                layers.reject_reasons.append(f"摘录未说明所问的{product}")
        if re.search("值得买|推荐|值得比较", question) and scene.kind == "products":
            layers.reject_reasons.append("品类名称不足以说明选购或推荐依据")
    for kind, cue, label in (
        ("hours", "营业时间|几点开门", "营业时间"), ("address", "地址", "地址"),
        ("contact", "电话|热线", "电话"), ("price", "多少钱|价格|参考价", "价格"),
        ("history", "哪年成立|成立时间", "成立年份"),
    ):
        if re.search(cue, question) and not fact_hits(kind, blob):
            layers.reject_reasons.append(f"缺少{label}")
    scopes = [_model_scope(blob, model) for model in models] if models else [blob]
    if re.search("规格|额定|参数", question) and not re.search("DPI|分辨率", question, re.I) and not all(re.search(r"\d+\s*(?:安培|伏特|[AVW])(?![A-Za-z])", scope) for scope in scopes):
        layers.reject_reasons.append("型号名称不能证明具体规格或额定参数")
    if re.search("适用范围|在售|保修|质保|认证|安全效果|适用场景", question):
        layers.reject_reasons.append("适用性、销售或保障条件仍需另行核实")
    if scene.kind == "products" and re.search("畅销|爆款", question) and not re.search("畅销|爆款|销量", blob):
        layers.reject_reasons.append("产品名称不能证明销量")
    layers.sufficient = bool(hits) and not layers.reject_reasons
    if not hits:
        layers.reject_reasons.append("摘录里没有该类型可核对事实")
    return layers


def scene_fact_supported(scene: Scene, text: str) -> bool:
    return evaluate_layers(scene, text).sufficient


def excerpt_window(text: str, limit: int = 180) -> str:
    return " ".join((text or "").split())[:limit]
