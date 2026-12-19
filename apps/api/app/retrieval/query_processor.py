"""把自然语言问题拆成商家线索、知识类型和检索词。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

TOKEN = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]{2,}")

# 问句里的功能词。去掉之后留下商家名、意图和实体。
STOP_PHRASES = (
    "什么时候",
    "有没有",
    "是不是",
    "哪些",
    "怎么",
    "如何",
    "请问",
    "一下",
    "什么",
    "时候",
    "是否",
    "商家",
    "官网",
    "提供",
    "关于",
    "其中",
    "里面",
    "吗",
    "呢",
    "的",
    "了",
    "是",
    "有",
    "在",
    "和",
    "与",
    "或",
    "中",
    "哪",
)

# 品牌理念在网页里常写成使命、愿景或价值观，不能要求原文出现“品牌理念”四个字。
PHILOSOPHY = ("品牌理念", "品牌使命", "品牌愿景", "价值观")
PHILOSOPHY_TERMS = ("使命", "愿景", "理念", "价值观")

# 问句用词与库内写法不一致时仍应检索到（同义词漏召回）。
SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("创立", "成立", "创始", "创始于", "成立于", "创立于"),
    ("门店", "分店", "店铺"),
    ("电话", "客服", "热线"),
    ("产品", "服务", "菜品", "商品", "饮品", "热销", "畅销", "爆款"),
    ("地址", "位置"),
    ("使命", "愿景", "理念", "价值观", "品牌理念"),
    ("加盟", "招商", "合作", "合伙人"),
)

# 触发词用于判断类型。检索词是知识库里更可能出现的写法。
INTENTS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("history", ("创立", "成立", "创始", "创始于", "历史", "哪一年", "什么时候"), ("创始于", "成立于", "创立于", "创始", "创立", "历史")),
    ("introduction", ("品牌介绍", "简介", "介绍"), ("介绍", "简介")),
    ("products", ("提供哪些", "服务", "产品", "菜品", "项目", "商品", "饮品", "热销", "畅销", "爆款", "卖什么", "都卖"), ("服务", "产品", "菜品", "商品", "饮品", "热销", "畅销", "爆款")),
    ("hours", ("营业时间", "几点营业", "几点开门", "营业"), ("营业时间", "营业")),
    ("address", ("地址", "在哪", "位置"), ("地址",)),
    ("contact", ("联系方式", "怎么联系", "电话", "邮箱"), ("电话", "邮箱", "联系")),
    ("stores", ("门店", "分店", "入驻"), ("门店", "入驻")),
    ("industry", ("所属行业", "行业"), ("行业",)),
    ("brand_name", ("品牌名称", "叫什么名字", "品牌名"), ("品牌",)),
    ("faq", ("常见问题", "问答", "加盟", "招商", "如何加盟", "怎样加盟", "合作流程"), ("加盟", "招商", "合作", "申请", "选址", "合同", "常见问题")),
)


@dataclass
class SearchTerm:
    text: str
    role: str


@dataclass
class ProcessedQuery:
    raw: str
    normalized: str
    merchant_hint: str = ""
    kind_hints: list[str] = field(default_factory=list)
    terms: list[SearchTerm] = field(default_factory=list)

    @property
    def keywords(self) -> list[str]:
        return [term.text for term in self.terms]

    @property
    def content_terms(self) -> list[str]:
        return [term.text for term in self.terms if term.role != "merchant"]


def process_query(question: str, merchant_names: list[str]) -> ProcessedQuery:
    normalized = " ".join(question.replace("？", " ").replace("?", " ").split())
    folded = normalized.casefold()
    merchant_hint = _merchant(folded, merchant_names)
    kind_hints: list[str] = []
    terms: list[SearchTerm] = []
    seen: set[str] = set()

    def add(text: str, role: str) -> None:
        cleaned = text.strip()
        key = cleaned.casefold()
        if len(cleaned) < 2 or key in seen:
            return
        seen.add(key)
        terms.append(SearchTerm(cleaned, role))

    if merchant_hint:
        add(merchant_hint, "merchant")
    for kind, cues, searches in INTENTS:
        if any(cue.casefold() in folded for cue in cues):
            kind_hints.append(kind)
            for word in searches:
                add(word, "intent")
    if any(phrase.casefold() in folded for phrase in PHILOSOPHY):
        if "introduction" not in kind_hints:
            kind_hints.append("introduction")
        for word in PHILOSOPHY_TERMS:
            add(word, "intent")
    leftover = folded
    if merchant_hint:
        leftover = leftover.replace(merchant_hint.casefold(), " ")
    for phrase in sorted(STOP_PHRASES, key=len, reverse=True):
        leftover = leftover.replace(phrase, " ")
    for _kind, cues, _searches in INTENTS:
        for cue in sorted(cues, key=len, reverse=True):
            leftover = leftover.replace(cue.casefold(), " ")
    for phrase in PHILOSOPHY:
        leftover = leftover.replace(phrase.casefold(), " ")
    for token in TOKEN.findall(leftover):
        if token in {phrase.casefold() for phrase in STOP_PHRASES}:
            continue
        add(token, "token")
    present = [term.text for term in terms]
    for group in SYNONYM_GROUPS:
        if any(word in folded or word in present for word in group):
            for word in group:
                add(word, "synonym")
    return ProcessedQuery(question.strip(), normalized, merchant_hint, kind_hints, terms)


def merchant_mentions(folded: str, names: list[str]) -> list[str]:
    """Keep mentions in reading order. Prefer the longest name at an overlapping span."""
    found = []
    remaining = folded
    for name in sorted({n.strip() for n in names if len(n.strip()) >= 2}, key=lambda s: (-len(s), s)):
        token = name.casefold()
        pos = remaining.find(token)
        if pos >= 0:
            found.append((pos, name))
            remaining = remaining.replace(token, " " * len(token))
    return [name for _, name in sorted(found)]


def _merchant(folded: str, names: list[str]) -> str:
    found = merchant_mentions(folded, names)
    return found[0] if found else ""
