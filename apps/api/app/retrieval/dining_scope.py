"""Scope single-branch addresses and menu totals for retrieval, not answer validation."""
import re
import unicodedata

from app.degeo import dining_details as meals


_LOCATION = re.compile(r"地址|门牌|位置|怎么走|在哪[里儿条]?|哪条(?:路|街|巷)|几号|导航")
_MULTI = re.compile(
    r"比较|对比|分别|各自|相差|差多少|哪个|哪家|几家店|更便宜|还是|冲突|矛盾|不一致|"
    r"店[和与或及、].{0,20}店|总价和|价[格钱]?[和与及].{0,12}价|"
    r"电话|专线|联系方式|营业|打烊|几点|停车|预订|订座|订位|配送|送餐|自提|退货|收货|寄件|"
    r"包含|包括|含有|人均|每人|会员|折扣|优惠|原价|特价|推荐"
)
_STORE_LEAD = re.compile(
    r"(?<![\w·])(?:麻烦(?:告诉我|帮我查查|问一下)?|请问下?|请给我|我?想问(?:下|一下)?|"
    r"(?:我们|我)?(?:打算|准备|想|要)?(?:打车|坐车|开车|导航|前往)?(?:去|到)|"
    r"(?:我|我们)?(?:订|约|选|预约|订好|订了)的(?:是|为)|分店名(?:是|为)|地址是|前往|在)"
)
_BRAND = re.compile(
    r"(?<!\w)([\u4e00-\u9fff]{2,20}(?:餐厅|面坊|面馆|小馆|食堂|饭店|餐馆|茶馆|酒楼|饭庄))"
    r"(?=的?[\u4e00-\u9fff]{1,14}店|有(?:好?几|多|[一二两三四五六七八九十\d]+)家(?:分店|门店))"
)
_GENERIC = re.compile(
    r"(?:这|那|哪|几|一|该|其他|其余|所有|各|很多|最近|附近|你们|你|新开|想去|选的|预约的|"
    r"实体|饭|酒店|总共|有几)(?:的)?(?:家)?(?:实体|门|分)?店|饭店|实体店|总店|连锁店|"
    r".*(?:附近|最近|几家|其他|哪家|实体)(?:门|分)?店"
)
_STREET = re.compile(r"(?:路|街|街道|巷|弄|大道|胡同|道|里|社区|园区|广场|镇|村|大厦)[甲乙丙丁东南西北]?\d+(?:-\d+)?号")
_ROUTE = re.compile(r"位于|坐落|开在|地址|导航[至到]|就在|位置[是在]")
_SITE = re.compile(r"路|街|巷|大道|胡同|广场|商场|中心|大厦|园区|楼|层|单元")
_QUOTED = re.compile(r'[「“《"]([^」”》"]{1,32})[」”》"]')
_SPEECH = re.compile(r"^(?:(?:我们|我)?(?:想问一下|想问|想吃|想买|要吃|打算吃|订一套|点一套|想点|推出|供应)|请问|问下)")
_SEGMENTS = re.compile(r"[。;!?\n]")


def _branches(text: str, merchant: str) -> set[str]:
    # Keep names intact, e.g. a shop in 新南街 is distinct from 南街.
    from app.degeo.requirements import _address_names

    if merchant:
        brand = merchant.partition("(")[0].strip()
        if brand and not brand.endswith("分店"):
            text = text.replace(brand, " ")
    text = _STORE_LEAD.sub(" ", text)
    text = re.sub(r"(?<=店)(?=有多远|门店|明确地址|\w{0,18}套餐|导航)", " ", text)
    return {name for name in _address_names(text, "") if name and not _GENERIC.fullmatch(name)}


def _address(question: str, text: str, merchant: str, branch: str) -> int:
    from app.degeo.requirements import _ADDRESS_DOUBT

    names = _branches(text, merchant)
    if len(names) != 1:
        return 0
    if branch not in names:
        return -1
    for line in _SEGMENTS.split(text):
        if branch not in _branches(line, merchant) or _ADDRESS_DOUBT.search(line):
            continue
        # Don't count a dish number, a phone or the year a branch opened.
        body = re.sub(r"\s+", "", line).replace(branch, "")
        if _STREET.search(body):
            return 1
        if not re.search(r"门牌|几号", question) and _ROUTE.search(body) and _SITE.search(body):
            return 1
    return 0


def _meal(text: str, merchant: str) -> tuple[str, str] | None:
    if merchant:
        text = text.replace(merchant, ",")
    text = _SPEECH.sub("", meals._compact(text))
    item = meals._meal(text)
    if not item:
        return None
    size, title = item
    quoted = _QUOTED.findall(text)
    if len(quoted) == 1 and "套餐" not in quoted[0] and not quoted[0].endswith("店"):
        title = quoted[0]
    return size, title


def _price(text: str, merchant: str, requested: tuple[str, str]) -> int:
    # Avoid borrowing a price from the next dish or a different party size.
    if text.count("套餐") != 1:
        return 0
    line = next(line for line in _SEGMENTS.split(text) if "套餐" in line)
    item = _meal(line, merchant)
    if not item:
        return 0
    size, title = item
    if size != requested[0]:
        return -1
    if any(pattern.search(line) for pattern in (meals._LIMIT, meals._NEGATIVE, meals._DOUBT)):
        return 0
    if requested[1] and title != requested[1]:
        return -1 if title else 0
    return int(bool(meals._price(meals._compact(line))))


def dining_match(question: str, text: str, merchant: str = "") -> int | None:
    """Return 1 for a matching lead, 0 for weak evidence, -1 for another scope.

    None leaves the existing ranking alone. An empty text yields 0 for a
    supported request. Never interpret a match as permission to answer or edit.
    """
    q, body, brand = (unicodedata.normalize("NFKC", value or "").casefold() for value in (question, text, merchant))
    if _MULTI.search(q):
        return None
    if _LOCATION.search(q) and "店" in q and not ("套餐" in q or meals._ASK_PRICE.search(q)):
        if not brand and (match := _BRAND.search(_STORE_LEAD.sub(" ", q))):
            brand = match[1]
        branches = _branches(q, brand)
        if len(branches) == 1:
            return _address(q, body, brand, next(iter(branches)))
    if meals.kind(q) == "price" and not (_LOCATION.search(q) or meals._OTHER_ASK.search(q) or meals._LIMIT.search(q)):
        requested = _meal(q, brand)
        if requested:
            branches = _branches(q, brand)
            if len(branches) > 1:
                return None
            if branches:
                named = _branches(body, brand)
                if len(named) != 1:
                    return 0
                if named != branches:
                    return -1
            return _price(body, brand, requested)
    return None
