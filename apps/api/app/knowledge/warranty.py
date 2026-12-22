"""Conservative warranty comparison for single-model Chinese product and FAQ statements.

Unknown qualifiers remain in the comparison key. A failed parse is not evidence
of agreement, and never authorizes a generated answer or a change to a site.
"""
from dataclasses import dataclass
from hashlib import sha256
import re
import unicodedata

KINDS = ("products", "faq")
TERM = re.compile(r"保修|质保")
_MODEL = re.compile(r"(?<![a-z0-9_-])[a-z]{1,12}(?:[-_][a-z]*)?\d[a-z0-9_-]*(?:\s+(?:pro|max|mini|plus|se|lite|ultra|air|sport|classic|premium)\b)?", re.I | re.ASCII)
_LENGTH = re.compile(r"(?<![\d.])([1-9]\d{0,2}|[一二两三四五六七八九十]{1,3})\s*(个月|年|月)(?![\d月日])")
_UNCERTAIN = re.compile(
    r"无保修|无质保|并非|未(?:含|承诺|确定|提供)|"
    r"不|没有|未必|可选|听说|据说|传闻|据称|尚待|暂未|似乎|可能|暂定|待核|以.+为准|或|另购|延保|延长|加购|至少|最多|最长|约|起步|以上|以下|以内|"
    r"非(?:全新|本店|官方)|未核|只限|除外|无免费|错误|误写|传言|否认|无效|"
    r"另计|赠送|示例|例如|预计|上限|范围|分期|[?~～]|(?<![a-z\d])[一二两三四五六七八九十0-9]+\s*[-—–至到/]"
)
# Only a source attribution can be dropped. Never discard a purchase channel or date.
_ATTRIBUTION = re.compile(r"^([一-鿿]{0,14}?)(?:商品页|产品页|售后说明|常见问题|faq)(?:注明|说明|写明|标明|显示|记载)?[:,]")
_DATE = re.compile(r"(?<!\d)((?:19|20)\d{2})年(?:(\d{1,2})月(?:(\d{1,2})日)?)?")
_CONDITIONS = (
    re.compile(r"签收|下单|开票|发货|激活|购买日|收货|付款"),
    re.compile(r"本店|本平台|旗舰店|专卖店|经销商|直营店|自营店|官网|门店|线下|线上|第三方|京东|天猫"),
    re.compile(r"全新|翻新|二手|样机|官翻"),
    re.compile(r"港版|国行|国内版|海外版|升级版|限量版|标准版|海外|境外|境内|大陆|港台|中国|香港|澳门|台湾|会员|非会员"),
    re.compile(r"整机|主机|电池|接收器|配件|充电线|按键|滚轮|外壳"),
    re.compile(r"免费|收费|付费|有偿"),
)


def normal(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def models(text: str) -> set[str]:
    return {m[0].replace(" ", "") for m in _MODEL.finditer(normal(text))}


def _number(word: str) -> int:
    if word.isdecimal():
        return int(word)
    mapped = word.translate(str.maketrans("一二两三四五六七八九", "1223456789"))
    if re.fullmatch(r"\d?十\d?", mapped):
        high, low = mapped.split("十")
        return int(high or 1)*10 + int(low or 0)
    return int(mapped) if len(mapped) == 1 and mapped.isdecimal() else 0


def _lengths(text):
    for m in _LENGTH.finditer(text):
        # Calendar years are four digits and cannot match. A calendar month
        # before a purchase is not a duration even if the unit is 月.
        if m[2] == "月" and ("年" in text[max(0, m.start()-2):m.start()] or m.start() < TERM.search(text).start()):
            continue
        yield m


def _body(text: str) -> str:
    text = normal(text).strip("。!; ")
    m = _ATTRIBUTION.match(text)
    if m:
        text = m[1] + text[m.end():].lstrip()
    return text


@dataclass(frozen=True)
class Policy:
    model: str
    scope: str
    months: int

    @property
    def group_kind(self):
        # The DB allows one active group per (library, kind). Keep independent
        # scopes separate without changing an item's original products/faq kind.
        return "warranty:" + sha256(self.scope.encode()).hexdigest()[:22]


def parse_policy(content: str) -> Policy | None:
    if not TERM.search(content):
        return None
    text = _body(content)
    if len(text) > 500 or not text or _UNCERTAIN.search(text) or re.search(r"[。!;]", text) or len(TERM.findall(text)) != 1:
        return None
    skus = models(text)
    lengths = list(_lengths(text))
    if len(skus) != 1 or len(lengths) != 1:
        return None
    match = lengths[0]
    months = _number(match[1]) * (12 if match[2] == "年" else 1)
    before, after = text[:match.start()], text[match.end():]
    if not 0 < months <= 240:
        return None
    # Do not assign unrelated durations (e.g. a return or replacement window).
    if not re.search(r"(?:保修|质保)(?:期|期限|时长)?(?:为|是|:)?\s*(?:自?(?:签收|下单|发票|开票|发货|激活|购买|收货|付款)(?:之?日)?起(?:算)?[, ]*)?$", before):
        return None
    if after.strip() and not re.fullmatch(r"[, ]*(?:自|从)?(?:签收|下单|开票|发货|激活|购买|收货|付款)(?:之?日)?起(?:算)?", after):
        return None
    # Preserve all remaining text, including unknown region, version, store,
    # product name, component, purchase date and channel, even if recall falls.
    scope = re.sub(r"\s+|[,，]", "", before + after)
    scope = re.sub(r"(保修|质保)(?:期限|时长|期)?(?:为|是|:)?", "保修", scope)
    scope = re.sub(r"(?:自|从)?(签收|下单|开票|发货|激活|购买|收货|付款)之?日起(?:算)?", r"\1日起", scope)
    scope = scope.replace("购入", "购买")
    return Policy(next(iter(skus)), scope, months)


def neutral_heading(heading: str, content: str) -> bool:
    """A heading can narrow a clause. Only discard a known neutral label."""
    title = normal(heading).strip(" ?。:")
    codes = models(title)
    if codes and codes != models(content):
        return False
    title = _MODEL.sub("", title)
    return bool(re.fullmatch(r"(?:的|售后|服务|说明|常见问题|问答|faq|政策|条款|保障|产品|商品|详情|"
                             r"保修|质保|期|多长|时间|多久|如何|是|有|几年|[ ]?鼠标| )*", title))


_PURCHASE = re.compile(
    r"(?:(?:19|20)\d{2}年(?:\d{1,2}月(?:\d{1,2}日)?)?)?"
    r"(?:在?(?:本店|官网|线上|线下|旗舰店|专卖店|直营店|门店|自营店|经销商|第三方|京东|天猫))?"
    r"(?:购买|购入|买)(?:的)?"
)
_ASK_TERM = re.compile(
    r"(?:的)?(?P<product>(?:办公|无线|有线|游戏|蓝牙)?鼠标|键盘|手机|耳机)?(?:的)?"
    r"(?:(?:自|从)(?P<anchor>签收|购买|下单|激活|开票|收货|发货|付款)(?:之?日)?起(?:算)?(?:的)?)?"
    r"(?:整机|主机|电池|接收器|配件|充电线|按键|滚轮|外壳)?(?:免费|收费|付费)?"
    r"(?:保修|质保)(?:期限|时长|期|时间)?(?:有|是|为|是有)?"
    r"(?:多久|多长(?:时间)?|几(?:个)?月|几年|多少年|多少个月|[一二两三四五六七八九十\d]{1,3}(?:年|个月))(?:吗|呢|么)?"
)


def duration_question(content: str, question: str) -> bool:
    """Direct quotation has a narrower contract than returning search leads."""
    if not eligible(content, question):
        return False
    query = normal(question).strip(" ?。")
    query = re.sub(r'^能否确认[“"](.+?)[”"]$', r"\1", query).rstrip("。")
    matches = list(_MODEL.finditer(query))
    if len(matches) != 1:
        return False
    sku = matches[0]
    before = re.sub(r"^(?:请问|想问一下|这款|型号为|型号)[, ]*", "", query[:sku.start()])
    before = before.replace(" ", "").replace("购入", "购买")
    after = query[sku.end():].replace(" ", "").replace(",", "")
    if re.search(r"非|未|不|除|仅|没有|无保修", before):
        return False
    source = normal(content).replace(" ", "").replace("购入", "购买")
    purchase = _PURCHASE.match(before)
    if purchase:
        # Match date AND its role, never turn a purchase into a delivery.
        if purchase[0].rstrip("的") not in source:
            return False
        before = before[purchase.end():]
    family_context = normal(content)[:_MODEL.search(normal(content)).start()].replace(" ", "")
    if before and not family_context.endswith(before):
        return False
    request = _ASK_TERM.fullmatch(after)
    if not request or (request["product"] and request["product"] not in source):
        return False
    if request["anchor"] and not re.search(request["anchor"] + r"(?:之?日)?起", source):
        return False
    return True


def eligible(content: str, question: str, *, merchant: str = "") -> bool:
    """Reject evidence when an explicitly requested condition is missing."""
    value, query = normal(content), normal(question)
    keys = models(query)
    if not TERM.search(value) or len(keys) != 1 or models(value) != keys:
        return False
    if re.search(r"非(?:本店|会员|官方)|不在|不是|除外|除.+外|去年|今年|上月|本月|上周|今天|昨天", query):
        return False
    if re.search(r"\d{4}[-./]\d{1,2}|\d{1,2}月(?:初|底|末)|\d{1,2}号", query):
        return False
    # Avoid inferring purchase months from the duration in the question.
    for month in re.findall(r"(?<![\d年])(\d{1,2})月(?!个)", query):
        if not any(m[2] and int(m[2]) == int(month) for m in _DATE.finditer(value)):
            return False
    # An explicit family immediately preceding the code distinguishes products
    # sharing a short designation. Generic words like "这款" are not families.
    before = query[:_MODEL.search(query).start()].rstrip()
    # A short "在…买" can look like a product family. Accept the shorthand
    # only for the selected seller named in both sources, immediately before
    # the model. Keep the unmodified question for every policy qualifier.
    seller = normal(merchant or "")
    if seller and seller in value and before == f"在{seller}买":
        before = ""
    prefix = re.split(r"[，,。:“”\s]|的|全新|翻新|购买|购入|请问|关于|这款|型号|核对|确认|产品|商品|鼠标",
                      before)[-1]
    if re.fullmatch(r"[\u4e00-\u9fff]{2,8}", prefix) and prefix not in value:
        return False
    for pattern in _CONDITIONS:
        if not set(pattern.findall(query)) <= set(pattern.findall(value)):
            return False
    for desired in _DATE.finditer(query):
        if not any(all(not a or (b and int(a) == int(b)) for a, b in zip(desired.groups(), when.groups()))
                   for when in _DATE.finditer(value)):
            return False
    return True
