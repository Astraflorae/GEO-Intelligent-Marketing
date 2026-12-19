"""从已取得的 HTML 里按规则摘出商家信息。没有依据的字段不生成条目。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from html.parser import HTMLParser

from app.diagnosis.extract import content_units
from app.knowledge import warranty
from app.knowledge.limits import PRODUCT_ITEM_CAP

PRODUCT_HEADING = re.compile(r"产品|服务|美食|菜品|项目|茶饮")
HISTORY_MARK = re.compile(r"创始于|创立于|成立于|始创于|创办于|品牌于\s*\d{4}|\d{4}\s*年(?:正式)?成立")
FOUNDER_HEADING = re.compile(r"创始人|创办人")
PHILOSOPHY_HEADING = re.compile(r"理念|使命|愿景|价值观")
JOIN_HEADING = re.compile(r"加盟|招商|合作流程|申请流程|合伙人|选址要求|加盟费用")
SOCIAL_PRODUCTS = {"微博", "抖音", "微信", "facebook", "instagram", "twitter", "youtube", "小红书"}
BRAND_NOISE = (
    "关于",
    "联系",
    "登录",
    "首页",
    "简介",
    "介绍",
    "创始",
    "公益",
    "投关",
    "历程",
    "吉祥",
    "招聘",
    "contact",
    "brand",
    "profile",
    "super",
    "news",
    "index",
    "privacy",
    "market",
)
INDUSTRY_MARK = re.compile(r"(?:所属行业|行业分类|行业)[:：]\s*([^\s，。；]{2,16})")
_CLOCK = r"(?:[01]?\d|2[0-3])[:：][0-5]\d|24[:：]00"
_INTERVAL = rf"(?:{_CLOCK})\s*[-~～至到–—]\s*(?:{_CLOCK})"
HOURS_MARK = re.compile(rf"(?<!\d)(?:{_INTERVAL})(?:\s*[,，、/]\s*(?:{_INTERVAL}))*(?!\d)"
                        rf"|营业\s*[至到]\s*(?:{_CLOCK})(?!\d)")
_HOURS_HEADING = re.compile(r"营业时间|营业时段|营业|开门时间|打烊时间")
_HOURS_SCOPE = re.compile(r"周[一二三四五六日天末]|星期|礼拜|工作日|双休日|节假日|每天|每日|天天|"
                          r"\d+[年月日]|\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|冬季|夏季|春季|秋季|暑假|寒假|"
                          r"早餐|午餐|晚餐|午市|晚市|夜宵|店")
_OTHER_WINDOW = re.compile(r"优惠|活动|预订|预约|取号|配送|客服|特价|招聘|报名|直播")
ADDRESS_MARK = re.compile(r"地址[:：]\s*([^\n。]{6,80})")
STORE_MARK = re.compile(r"(?:门店|入驻城市).{0,24}\d+")
PHONE_MARK = re.compile(r"(?<!\d)(?:1[3-9]\d{9}|0\d{2,3}-?\d{7,8})(?!\d)")
EMAIL_MARK = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
FAQ_MARK = re.compile(r"问[:：]\s*([^\n？?]{2,40})[？?]\s*答[:：]\s*([^\n。]{2,120})")
DETAIL_CLASS = re.compile(r"detail|intro|about|desc|content", re.I)
PRODUCT_BOX = re.compile(r"best-selling|product-name|goods-name|sku-name|menu-name|spu-name|item-title|card-title|goods-title|product-title|selling-name", re.I)
JSON_LD = re.compile(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S)


PRODUCT_SECTION = re.compile(r"畅销|热销|爆款|产品|饮品|商品|menu|selling", re.I)
GENERIC_PRODUCT = re.compile(
    r"^(?:畅销|热销|爆款)?(?:产品|商品|饮品|服务)(?:一览|列表|中心)?$|^best[- ]selling(?: products)?$|核心品类|季节限定新品|品牌联名",
    re.I,
)
NAV_JUNK = re.compile(
    r"^(?:产品中心|全部产品|产品系列|解决方案|新闻中心|投资者关系|关于我们|联系我们|人才招聘|加入我们|"
    r"服务支持|技术支持|下载中心|视频中心|案例中心|合作伙伴|会员中心|购物车|立即购买|了解更多|查看更多|"
    r"更多|返回|首页|登录|注册|搜索|官网|English|中文|Products|Support|About|News|Careers|"
    r"Investor|Contact|Home|Search|Download|Menu)$",
    re.I,
)
CHROME_TAGS = {"nav", "header", "footer", "aside"}


@dataclass
class ItemDraft:
    kind: str
    content: str
    evidence: str
    section_title: str = ""
    section_path: str = ""
    entity_key: str = ""


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.description = ""
        self.site_name = ""
        self.h1: list[str] = []
        self.paragraphs: list[str] = []
        self.lists: list[tuple[str, str]] = []
        self.heading = ""
        self.skip = 0
        self.capture: str | None = None
        self.buffer: list[str] = []
        self.summary = ""
        self.in_details = False
        self.faqs: list[tuple[str, str]] = []
        self.process: list[tuple[str, str]] = []
        self.products: list[tuple[str, str]] = []
        self.schedule_lines: list[str] = []
        self.policy_lines: list[tuple[str, str, str]] = []
        self.policy_context: list[str] = []
        self.headings: dict[str, str] = {}
        self.box = False
        self.box_class = ""
        self.chrome = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {key.lower(): value or "" for key, value in attrs}
        if tag in {"script", "style", "noscript"}:
            self.skip += 1
            return
        if tag in CHROME_TAGS:
            self.chrome += 1
        if self.skip:
            return
        if tag == "meta":
            name = attr.get("name", "").lower()
            prop = attr.get("property", "").lower()
            if name == "description" and not self.description:
                self.description = _clean(attr.get("content", ""))
            if prop == "og:site_name" and not self.site_name:
                self.site_name = _clean(attr.get("content", ""))
        if tag == "details":
            self.in_details = True
        if tag in {"title", "h1", "h2", "h3", "h4", "p", "li", "summary", "td", "article", "figcaption"} or (
            tag == "div" and (DETAIL_CLASS.search(attr.get("class", "")) or PRODUCT_BOX.search(attr.get("class", "")))
        ):
            self.capture = tag
            self.buffer = []
            self.box = bool(tag == "div" and PRODUCT_BOX.search(attr.get("class", "")))
            self.box_class = attr.get("class", "") if self.box else self.box_class
        if tag == "img":
            alt = _clean(attr.get("alt", "") or attr.get("title", ""))
            if self.chrome == 0 and _product_label(alt):
                self.products.append((alt, self.heading))

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"}:
            self.skip = max(0, self.skip - 1)
            return
        if tag in CHROME_TAGS:
            self.chrome = max(0, self.chrome - 1)
        if self.skip or self.capture != tag:
            if tag == "details":
                self.in_details = False
            return
        text = _clean("".join(self.buffer))
        self.capture = None
        if not text:
            return
        if tag in {"h1", "h2", "h3", "h4", "p", "div", "td", "li", "article", "figcaption"}:
            self.schedule_lines.append(text[:500])
        if (tag in {"p", "li", "div", "article"} and not self.chrome
                and len(text) <= 159 and warranty.parse_policy(text)):
            # Work from a complete block, before the list/FAQ length caps.
            # Never attach a question's SKU to an answer that omits it.
            title = self.summary if self.in_details else self.heading
            if all(warranty.neutral_heading(t, text) for t in (*self.headings.values(), title)):
                faq = self.in_details or bool(re.search("常见问题|FAQ|问答", title, re.I))
                self.policy_lines.append(("faq" if faq else "products", text, title or "售后保修"))
        if tag in {"h1", "h2", "h3", "h4"}:
            self.headings = {k: v for k, v in self.headings.items() if k < tag}
            self.headings[tag] = text
        if tag == "title" and not self.title:
            self.title = text[:200]
        elif tag == "h1" and len(self.h1) < 4:
            self.h1.append(text[:80])
        elif tag in {"h2", "h3", "h4"}:
            self.heading = text[:80]
        elif tag == "summary":
            self.summary = text[:80]
        elif tag in {"p", "div", "td", "article", "figcaption"}:
            self.paragraphs.append(text[:500])
            if self.chrome == 0 and self.box and _product_label(text):
                self.products.append((text[:40], self.heading or _section_from_class(self.box_class)))
            if self.chrome == 0 and tag == "figcaption" and _product_label(text):
                self.products.append((text[:40], self.heading))
            if self.summary and self.in_details:
                self.faqs.append((self.summary, text[:240]))
                self.summary = ""
            if self.heading and JOIN_HEADING.search(self.heading):
                self.process.append((self.heading, text[:240]))
            self.box = False
        elif tag == "li" and self.heading:
            if self.chrome > 0:
                return
            self.lists.append((self.heading, text[:80]))
            if FOUNDER_HEADING.search(self.heading) or PHILOSOPHY_HEADING.search(self.heading) or JOIN_HEADING.search(self.heading):
                self.paragraphs.append(text[:500])
            if JOIN_HEADING.search(self.heading):
                self.process.append((self.heading, text[:240]))

    def handle_data(self, data: str) -> None:
        if not self.skip and not self.chrome:
            self.policy_context.append(data)
        if self.skip or self.capture is None:
            return
        self.buffer.append(data)


def _hour_items(visible: str):
    # A range alone might be a promotion or booking window. Only inherit an
    # explicit opening-hours heading across a list of schedule rows.
    inherited = False
    scope = ""
    header = ""
    for line in re.split(r"[\n。？！]", visible):
        heading = bool(_HOURS_HEADING.search(line))
        if not heading and not inherited:
            continue
        if heading and not HOURS_MARK.search(line):
            header = line.strip()
            scope = _HOURS_HEADING.sub("", line).strip(" ：:")
            inherited = not scope or bool(_HOURS_SCOPE.search(scope) and len(scope) <= 24)
            continue
        start = 0
        matched = False
        for match in HOURS_MARK.finditer(line):
            prefix = line[start:match.start()].strip(" ，,;；、")
            fragment = line[start:match.end()].strip(" ，,;；、")
            start = match.end()
            if _OTHER_WINDOW.search(prefix) and not _HOURS_HEADING.search(fragment):
                continue
            if not _HOURS_HEADING.search(fragment) and not (
                (inherited or matched) and (not prefix or _HOURS_SCOPE.search(prefix))
            ):
                continue
            matched = True
            qualifier = _HOURS_HEADING.sub("", prefix).strip(" ：:为是")
            if inherited and not heading and not qualifier and scope:
                qualifier = scope
                fragment = header + " " + fragment
            value = _clean(match[0])
            if _HOURS_SCOPE.search(qualifier):
                value = _clean(qualifier[-48:] + " " + value)
            yield ItemDraft("hours", value, fragment[-100:], "营业时间", "营业时间", _entity_key(value))
        if not matched or heading:
            scope = ""
        inherited = matched


def extract_items(html: str) -> list[ItemDraft]:
    reader = _Reader()
    reader.feed(html)
    reader.close()
    visible = "\n".join([reader.title, reader.description, *reader.h1, *reader.paragraphs, *[text for _heading, text in reader.lists]])
    found: list[ItemDraft] = []
    brand = reader.site_name or (reader.h1[0] if len(reader.h1) == 1 else "") or _title_name(reader.title)
    if any(word in brand.lower() for word in BRAND_NOISE):
        brand = reader.site_name
    if 1 < len(brand) <= 20:
        evidence = reader.site_name or (reader.h1[0] if reader.h1 else reader.title)
        found.append(ItemDraft("brand_name", brand, evidence or brand, "品牌名称", "品牌名称", _entity_key(brand)))
    intro = _longest([line for line in reader.paragraphs if not warranty.TERM.search(line)])
    if not intro and content_units(reader.description) >= 12 and not warranty.TERM.search(reader.description):
        intro = reader.description
    if intro and content_units(intro) >= 12:
        found.append(ItemDraft("introduction", intro[:240], intro[:240], "品牌介绍", "品牌介绍", _entity_key(intro[:40])))
    for heading, text in reader.lists:
        if PHILOSOPHY_HEADING.search(heading) and content_units(text) >= 8:
            found.append(ItemDraft("introduction", text[:240], f"{heading}：{text}"[:240], heading[:80], heading[:80], _entity_key(text[:40])))
    industry = INDUSTRY_MARK.search(visible)
    if industry:
        found.append(ItemDraft("industry", industry.group(1), industry.group(0)[:80], "所属行业", "所属行业", _entity_key(industry.group(1))))
    history = _history([reader.description, *reader.h1, *reader.paragraphs])
    if history:
        found.append(ItemDraft("history", history[:240], history[:240], "品牌历史", "品牌历史", _entity_key(history[:40])))
    products: list[str] = []
    policy_faqs = set()
    # Do not sever a rule from an exception elsewhere on the same page.
    # For ambiguous layouts preserve the page as a lead for manual review.
    has_exception = re.search(r"仅限|除外|另见|例外|不适用|不含|详见|仅适用|限于|以.{1,60}?为准|海外版|国行版|港版|"
                              r"特殊情况|另行|须满足|需要满足|不包括|分地区|仅对|部分地区|仅面向",
                              "".join(reader.policy_context))
    for kind, text, heading in ([] if has_exception else reader.policy_lines):
        if kind == "products":
            if len(products) >= PRODUCT_ITEM_CAP or text in products:
                continue
            products.append(text)
        else:
            if len(policy_faqs) >= 8 or text in policy_faqs:
                continue
            policy_faqs.add(text)
        policy = warranty.parse_policy(text)
        key = f"{policy.group_kind}:{policy.months}"
        found.append(ItemDraft(kind, text, text, heading, heading, key))
    for heading, text in reader.lists:
        if len(products) >= PRODUCT_ITEM_CAP:
            break
        if PRODUCT_HEADING.search(heading) and _product_label(text, heading) and text not in products:
            products.append(text)
            found.append(_product_draft(text, heading, f"{heading}：{text}"))
        if len(products) >= PRODUCT_ITEM_CAP:
            break
    named = [(name, heading) for name, heading in reader.products] + [(name, "结构化产品") for name in _json_ld_products(html)]
    for name, heading in named:
        if len(products) >= PRODUCT_ITEM_CAP:
            break
        if name not in products and _product_label(name, heading):
            products.append(name)
            section = heading if heading and PRODUCT_SECTION.search(heading) else heading
            found.append(_product_draft(name[:40], section, f"{section}：{name}"[:80] if section else name[:80]))
        if len(products) >= PRODUCT_ITEM_CAP:
            break
    stores = []
    for paragraph in reader.paragraphs:
        for sentence in re.split(r"[。！]", paragraph):
            sentence = _clean(sentence)
            if STORE_MARK.search(sentence) and sentence not in stores:
                stores.append(sentence[:180])
                found.append(ItemDraft("stores", sentence[:180], sentence[:180], "门店信息", "门店信息", _entity_key(sentence[:40])))
            if len(stores) >= 3:
                break
        if len(stores) >= 3:
            break
    ordered = "\n".join([reader.title, reader.description, *reader.schedule_lines])
    found.extend(_hour_items(ordered))
    contacts: list[str] = []
    for match in list(PHONE_MARK.finditer(visible)) + list(EMAIL_MARK.finditer(visible)):
        value = match.group(0)
        if value not in contacts:
            contacts.append(value)
            found.append(ItemDraft("contact", value, _window(ordered, value), "联系方式", "联系方式", _entity_key(value)))
        if len(contacts) >= 4:
            break
    addresses: list[str] = []
    for match in ADDRESS_MARK.finditer(visible):
        value = _clean(match.group(1))
        if value and value not in addresses:
            addresses.append(value)
            found.append(ItemDraft("address", value, match.group(0)[:120], "地址", "地址", _entity_key(value)))
        if len(addresses) >= 3:
            break
    faqs = list(reader.faqs)
    grouped: dict[str, list[str]] = {}
    for heading, step in reader.process:
        grouped.setdefault(heading, [])
        if step not in grouped[heading]:
            grouped[heading].append(step)
    for heading, steps in grouped.items():
        faqs.append((heading, " ".join(steps)))
    for match in FAQ_MARK.finditer(visible):
        faqs.append((match.group(1), match.group(2)))
    seen_faq: set[str] = set()
    for question, answer in faqs:
        if len(seen_faq) + len(policy_faqs) >= 8:
            break
        if answer in policy_faqs:
            continue
        content = f"{question} {answer}".strip()
        if content in seen_faq:
            continue
        seen_faq.add(content)
        found.append(ItemDraft("faq", content[:400], content[:400], question[:80], question[:80], _entity_key(question)))
        if len(seen_faq) >= 8:
            break
    return _unique(found)


def _title_name(title: str) -> str:
    if not title:
        return ""
    part = re.split(r"\s[-_|丨]\s", title)[0].strip()
    return part[:40]


def _longest(paragraphs: list[str]) -> str:
    ranked = [item for item in paragraphs if content_units(item) >= 20 and not item.startswith(("地址", "电话", "邮箱", "营业时间"))]
    if not ranked:
        return ""
    return max(ranked, key=content_units)[:240]


def _history(paragraphs: list[str]) -> str:
    for paragraph in paragraphs:
        if not HISTORY_MARK.search(paragraph):
            continue
        for sentence in re.split(r"[。！]", paragraph):
            if HISTORY_MARK.search(sentence):
                return _clean(sentence)
    return ""


def _window(text: str, needle: str) -> str:
    index = text.find(needle)
    if index < 0:
        return needle
    return _clean(text[max(0, index - 12) : index + len(needle) + 12])


def _clean(value: str) -> str:
    return " ".join(value.split())


def _section_from_class(css: str) -> str:
    blob = (css or "").lower()
    if "best-selling" in blob or "hot-sale" in blob:
        return "热销商品"
    if "product" in blob or "goods" in blob:
        return "产品"
    return ""


def _product_draft(name: str, section: str, evidence: str) -> ItemDraft:
    title = _clean(section)[:80]
    path = " / ".join(part for part in (title,) if part)
    return ItemDraft("products", name, evidence, title, path, _entity_key(name))


def _entity_key(text: str) -> str:
    return re.sub(r"[\s\-_/]+", "", _clean(text)).casefold()[:80]


def is_nav_junk(text: str, section: str = "") -> bool:
    value = _clean(text)
    if not value:
        return True
    if NAV_JUNK.search(value) or GENERIC_PRODUCT.search(value):
        return True
    heading = _clean(section)
    if heading and NAV_JUNK.search(heading) and len(value) <= 6:
        return True
    return False


def _product_label(text: str, section: str = "") -> bool:
    value = _clean(text)
    if not (1 < len(value) <= 30) or value.casefold() in SOCIAL_PRODUCTS or warranty.TERM.search(value):
        return False
    lowered = value.casefold()
    if is_nav_junk(value, section):
        return False
    if any(word in value or word in lowered for word in ("关于", "登录", "首页", "配料", "成分", "售价", "销量", "￥", "¥", "logo", "icon")):
        return False
    return bool(re.search(r"[\u4e00-\u9fffA-Za-z]", value))


def _json_ld_products(html: str) -> list[str]:
    names: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return
        types = node.get("@type") or node.get("type") or ""
        label = types if isinstance(types, str) else " ".join(str(item) for item in types)
        if re.search(r"Product|MenuItem|Offer", str(label), re.I):
            name = _clean(str(node.get("name") or ""))
            if _product_label(name):
                names.append(name[:40])
        for value in node.values():
            if isinstance(value, (dict, list)):
                walk(value)

    for match in JSON_LD.finditer(html):
        raw = match.group(1).strip()
        try:
            walk(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return names


def _unique(items: list[ItemDraft]) -> list[ItemDraft]:
    seen: set[tuple[str, str]] = set()
    kept: list[ItemDraft] = []
    for item in items:
        content = _clean(item.content)
        if not content:
            continue
        ident = item.entity_key or _entity_key(content)
        key = (item.kind, ident or content)
        if key in seen:
            continue
        seen.add(key)
        kept.append(item)
    return kept
