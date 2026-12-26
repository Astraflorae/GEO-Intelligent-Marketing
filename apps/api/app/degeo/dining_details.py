"""Single-purpose dining contacts and prices for one named meal and party size."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal

from app.degeo import call_window

_SEAT = r"(?:座位|餐位|席位|桌位|餐桌|位子)"
_TABLE = re.compile(r"(?:留|[订定])一?[张个](?:大|[两二三四五六七八九十\d]+人)?桌(?!布|椅|面)|留个座(?:位)?")
_BOOK = re.compile(rf"订[座位桌台]|定[座桌台]|{_TABLE.pattern}|预[约订定留][^,]{{0,36}}?{_SEAT}|{_SEAT}预[订定约]|堂食预[订定约]")
_TIMING = re.compile(r"多久|多长|提前量|何时|多少(?:天|分钟|小时)|几(?:天|分钟|小时|日|点)|最早|截止|之前|以后|来得及|时限|时间|期限")
_ADVANCE = re.compile(rf"提前(?=(?:打电话)?(?:订[座位桌台]|预[约订定留]|{_TABLE.pattern}))")
_QUALIFIED = re.compile(r"会员|专享|专用卡|需提前|须提前|至少提前|最少提前|限(?:定|时|量)|仅[对向为]|满\d+人|人以上|人以下")
_CALL = re.compile(r"电话|热线|专线|号码|拨|打哪|打什么|打几|打多少")
_PHONE_CONTEXT = re.compile(r"打(?:给)?\d{3}|接听|接电话|有人接|接线|接通")
_BOOKING_CONTEXT = re.compile(r"订(?:早|午|晚)(?:饭|餐)|订包间|订包厢|订餐位|订.{0,12}(?:桌|座位|位子)|电话预约")
_KNOWN_DELIVERY = re.compile(
    r"(?:我(?:们)?)?(?:现在|目前)?(?:手里|手上|手头|这边)?(?:只|已经|已)?(?:有|知道|记得|存了)"
    r"(?:一个)?(?:叫|点|订)?(?:外送|外卖|配送|送餐)(?:的)?(?:电话|热线|专线|号码)(?:号码)?(?:了)?"
)
_OTHER = re.compile(
    r"外卖|配送|送餐|外送|外带|自取|下单|点餐|订餐(?!桌|位)|加盟|招商|招聘|应聘|投诉|售后|"
    r"传真|报修|失物|微信|邮箱|包间|包厢|团餐|团购|客服|采购|销售|订单|客房|咨询|详情|另见"
)
_NUMBER = r"(?:[0-9]+|[零〇一二两三四五六七八九十百]+)"
_PARTY = re.compile(rf"(?<![\d零〇一二两三四五六七八九十百])({_NUMBER}|单|双)(?:个?人|位)(?:份|用)?")
_QUANTITY = re.compile(rf"(?<![\d零〇一二两三四五六七八九十百])({_NUMBER}|单|双|几|多少)整?[套份桌]")
_MENU_TITLE = re.compile(
    r'(?:吃|选|尝|点|来)(?:一整?[套份])?(?:「([^「」]+)」|“([^“”]+)”|《([^《》]+)》|"([^"]+)")'
    r',(?:按|按着|按照|照|根据|看)(?:菜单|餐牌|价目表)(?:上|中|里)?的?$'
)
_MONEY = re.compile(
    rf"(?<![\d.零〇一二两三四五六七八九十百])(?:¥|人民币|RMB)?({_NUMBER}(?:\.[0-9]{{1,2}})?)"
    r"(元|块钱?|圆)?(?:整)?(?:每套|每份|/[套份])?$"
)
_ASK_PRICE = re.compile(r"价格|售价|价钱|多少钱|多少元|多少块|怎么卖|怎么收费|几块|几元|总价|单价|卖多少|要多少|卖几")
_LIMIT = re.compile(r"工作日|周末|周[一二三四五六日天]|星期|节假|假期|仅限|仅供|仅在|专供|只限|限定|除外|午市|晚市|早市|"
                    r"今天|今日|明天|晚上|中午|早餐|晚餐|午餐|小时|几点|提前|最迟|时段|分机|转接")
_OTHER_ASK = re.compile(r"地址|位置|邮箱|营业|包括|含|送什么|能否|是否|可不可以|有无|有吗|推荐|几人|几点|"
                        r"哪个店|怎么走|排队|最晚|什么时候|比较|对比|分别|评价|口碑|停车|预付|押金|订金|有效|能用吗")
_NEGATIVE = re.compile(r"不|并非|取消|停用|停订|停止|暂停|停供|作废|注销|失效|已满|售罄|勿拨|禁止|没有|"
                       r"无效|未开通|已改|更换|已换|停售|下架|错误|有误|非本人|只接受|只支持|无法|无(?:预订|订位|订座)")
_DOUBT = re.compile(r"可能|或许|大概|也许|据闻|传闻|暂时|好像|据说|据称|听说|曾经|原来|此前|以前|曾用|旧号|原号|"
                    r"原先|过期|拟定|暂定|还没|尚未|待定|待核|待确认|未核|未确认|是否|参考|示例|例如|[?]|吗")
_NOT_TOTAL = re.compile(r"优惠|促销|套餐券|代金|抵扣|折|减免|立减|会员|活动|特价|原价|补差|加收|人均|平摊|均摊|各付|"
                        r"每位|每人|一人一|单人价|/人|元起|差价|订金|押金|另付|另计|加购|预付|大约|"
                        r"以上|以下|左右|起售|起价|区间|至多|至少|最低|最高|每个人|人手|各自|各要|各点|各来|"
                        r"另点|另要|再点|再来|再加|再要|加一套|[~—]")
_BRANCH = re.compile(r"[\u4e00-\u9fff0-9a-zA-Z]{1,48}?店")
_PREFIX = re.compile(r"^(?:请问|麻烦问一下|问下|我?想(?:了解|知道|在|去)?|打算去|在|去|到|给|预[订定约]|打电话|的)+")


def _compact(text: str) -> str:
    return re.sub(r"[^\S\n]", "", unicodedata.normalize("NFKC", text or ""))


def kind(question: str) -> str:
    """Route even ambiguous questions in these families so they cannot fall back to a bare number."""
    if call_window.request(question):
        return "contact"
    q = _compact(question)
    if (_CALL.search(q) or _PHONE_CONTEXT.search(q)) and (
            _BOOK.search(q) or _BOOKING_CONTEXT.search(q) or _PHONE_CONTEXT.search(q) and _TIMING.search(q)):
        return "contact"
    if "套餐" in q and _PARTY.search(q) and _ASK_PRICE.search(q):
        return "price"
    return ""


def _branches(text: str) -> set[str]:
    return {_PREFIX.sub("", m[0]) for m in _BRANCH.finditer(text)} - {"这家店", "本店", "该店", "门店", "店", ""}


def _contact_query(q: str) -> str:
    # Omit only a stand-alone statement of an already known delivery contact.
    # Keep comparisons, multiple requests, and questions about the other number.
    clauses = re.split(r"([,;。?!\n])", q)
    for i in range(0, len(clauses), 2):
        if _KNOWN_DELIVERY.fullmatch(clauses[i]) and (i + 1 == len(clauses) or clauses[i + 1] != "?"):
            clauses[i] = ""
    request = "".join(clauses)
    if (_BOOK.search(request) and _CALL.search(request)
            and re.search(r"多少|哪[个条一]|什么|请给|请问|求", request)
            and not re.search(r"同一|一样|相同|还是|通用|也能|也可以|不同", request)):
        return request
    return q


def _phones(sentence: str) -> set[str]:
    # Import here to avoid a circular dependency through scenes.
    from app.degeo.facts import PHONE_RE

    phones = set()
    previous = ""
    for clause in sentence.split(","):
        number = PHONE_RE.search(clause)
        if number and not _OTHER.search(clause):
            before, after = clause[:number.start()], clause[number.end():]
            # A preceding clause can only carry the purpose into a direct call
            # instruction, never into an adjacent department's contact.
            direct = re.fullmatch(r"(?:请|可|可以|需)?(?:拨打?|致电|打)?(?:电话|专线|热线|号码)?[:为是]?", before)
            assigned = (_BOOK.search(before) and re.search(r"(?:电话|专线|热线|号码|拨打?|致电|打|:)(?:号码)?[:为是]?$", before))
            linked = direct and _BOOK.search(previous) and not _OTHER.search(previous)
            if (after == "办理预约" and linked and re.fullmatch(r"(?:请|可|可以|需)?(?:拨打?|致电|打)(?:电话)?", before)):
                phones.add(number[0].replace("-", ""))
            elif after == "预订" and re.fullmatch(r"(?:到店用餐|堂食)(?:请|可|可以)?(?:拨打?|致电)", before):
                phones.add(number[0].replace("-", ""))
            elif not after and (assigned or linked) and not re.search(r"\d$", before):
                phones.add(number[0].replace("-", ""))
            elif not before and re.match(r"(?:为|是)", after) and _CALL.search(after) and _BOOK.search(after):
                phones.add(number[0].replace("-", ""))
            elif (_BOOK.fullmatch(after)
                  and re.search(r"(?:^|请|可|可直接|可以|需)(?:拨打?|致电|打)(?:电话|专线|热线)?$", before)):
                phones.add(number[0].replace("-", ""))
        previous = clause
    return phones


def _amount(token: str) -> str:
    """Canonical currency/size, including Chinese integers through 999. Refuse ambiguous 一百八."""
    if re.fullmatch(r"(?:0|[1-9][0-9]{0,5})(?:\.[0-9]{1,2})?", token):
        number = Decimal(token)
        return format(number.normalize(), "f") if number else ""
    digits = token.translate(str.maketrans("单双一二两三四五六七八九〇零", "12122345678900"))
    if token.isascii() or not re.fullmatch(r"[0-9十百]+", digits):
        return ""
    if re.fullmatch(r"[1-9]百(?:0[1-9]|[1-9]十[1-9]?)?", digits):
        rest = digits[2:]
        return digits[0] + (rest or "00").replace("十", "").ljust(2, "0")
    if re.fullmatch(r"[1-9]?十[1-9]?", digits):
        high, low = digits.split("十")
        return (high or "1") + (low or "0")
    return digits if re.fullmatch("[1-9]", digits) else ""


def _title(text: str) -> str:
    prefix = _PARTY.sub("", text.partition("套餐")[0])
    # A quoted dish in the preceding clause can be the subject of a direct
    # reference to its menu price. Ignore unrelated quoted text elsewhere.
    if named := _MENU_TITLE.search(prefix):
        return next(label for label in named.groups() if label)
    title = re.split(r"店|餐厅|饭馆|餐馆|酒楼|小馆|食堂|的|[,:()]", prefix)[-1]
    title = re.sub(r"^(?:请问|你们|我?想点|一份|一套|点|来|堂食|要|买)+", "", title)
    return title.strip("「」《》“”")


def _meal(text: str) -> tuple[str, str] | None:
    parties = list(_PARTY.finditer(text))
    if not parties or len(parties) > 2 or text.count("套餐") != 1 or _NOT_TOTAL.search(text):
        return None
    # A total for several orders cannot be answered with one menu price.
    if any(_amount(n) != "1" for n in _QUANTITY.findall(text)) or len(re.findall(r'[「“《]|"[^"]+"', text)) > 1:
        return None
    party = _amount(parties[-1][1])
    if len(parties) == 2:
        diners, size = parties
        between = text[diners.end():size.start()]
        if (party != _amount(diners[1]) or diners.start() > text.index("套餐")
                or not re.match(r"(?:打算|准备|计划|想|决定|要|去|点|吃|用餐|,)", between)
                or re.search(r"各|分别|另外|加一", between)):
            return None
    if not party or len(party) > 2 or re.search(r"[一二三四五六七八九十两\d][-至到/或、]", text):
        return None
    if re.search(r"套餐(?:[A-Za-z]|第|[一二三四五六七八九十两\d]+号)", text):
        return None
    # Compare the whole remaining title, never a substring of another offer.
    return party, _title(text)


def may_answer(question: str, text: str, *, merchant_name: str = "") -> bool:
    """Guard against inferring absence from uncertain site copy. Never a positive fact test."""
    if query := call_window.request(question, merchant_name=merchant_name):
        return call_window.assess(query, text).review
    q, target = _compact(question), kind(question)
    branches, meal = _branches(q), _meal(q)
    for sentence in re.split(r"[。;!\n]", _compact(text)):
        local = _branches(sentence)
        if branches and local and local.isdisjoint(branches):
            continue
        if target == "contact":
            if _BOOK.search(sentence) or (_CALL.search(sentence) and not _OTHER.search(sentence)):
                return True
        elif target == "price" and "套餐" in sentence:
            if not meal:
                return True
            sizes = {_amount(n) for n in _PARTY.findall(sentence)}
            if sizes and "" not in sizes and meal[0] not in sizes and not re.search(r"[-至到/或、~]", sentence):
                continue
            title = _title(sentence)
            if not title or not meal[1] or title == meal[1] or sentence.count("套餐") > 1:
                return True
            if meal[1] in title and any(p.search(title) for p in (_NOT_TOTAL, _NEGATIVE, _DOUBT, _LIMIT)):
                return True
    return False


def _price(sentence: str) -> str:
    tail = _PARTY.sub("", sentence.partition("套餐")[2])
    price = _MONEY.search(tail)
    if not price or not (price[2] or price[0].startswith(("¥", "人民币", "RMB"))):
        return ""
    # The price label may follow or precede one unit marker.
    label = tail[:price.start()].lstrip(",的:()")
    unit = re.search(r"[每一1]整?[套份]|整套", label)
    if unit:
        if unit.start() and unit.end() != len(label):
            return ""
        label = label[:unit.start()] + label[unit.end():]
    if not re.fullmatch(r"的?(?:价格|售价|总价|标价|价钱|定价|单价|价|卖|需|要|收|共计|合计|共)?"
                        r"(?:为|是|:|需|要)?", label):
        return ""
    return _amount(price[1])


def _scan(question: str, entries: list[str]) -> tuple[set[str], bool]:
    q, target = _compact(question), kind(question)
    found, denied = set(), False
    if target == "contact":
        q = _contact_query(q)
        # “接听堂食订座的专线号码是多少” asks for a number, not a call window.
        q = re.sub(r"接听(?=(?:堂食)?订[座桌位]的?(?:电话|热线|专线)(?:号码)?(?:是|为)?多少)", "", q)
        # Route broader booking requests here to prevent a generic phone
        # match from proving a schedule, private-room policy or party limit.
        if not _BOOK.search(q) or _PHONE_CONTEXT.search(q) or re.search(r"那家|哪家|这几家", q):
            return found, denied
        # Only normalize the adverb when the user asks for the number.
        # "提前多久" or a specific booking cutoff requires separate evidence.
        if _TIMING.search(q) or _QUALIFIED.search(q) or re.search(r"应该提前|需要提前|能提前|可提前|能订到|留得住|有空桌|还有位", q):
            return found, denied
        if re.search(r"哪(?:个|条|一)|号码多少|电话多少|什么号码|什么电话|电话是?多少|专线是?多少|请给", q):
            q = _ADVANCE.sub("", q)
    if not target or _OTHER_ASK.search(q) or _LIMIT.search(q) or _OTHER.search(q):
        return found, denied
    if target == "contact" and (_ASK_PRICE.search(q) or "套餐" in q or re.search(r"\d{3}|吗|有几|几个", q)):
        return found, denied
    meal = _meal(q) if target == "price" else None
    if target == "price" and (not meal or _CALL.search(q)):
        return found, denied
    branches = _branches(q.replace("去店里", "去堂食") if target == "contact" else q)
    if len(branches) > 1:
        return found, denied
    for entry in entries:
        if target == "price" and re.search(r"\d[^\S\n]+\d", entry):
            continue  # Never create a new price by concatenating adjacent digits.
        for sentence in re.split(r"[。;!\n]", _compact(entry)):
            local = _branches(sentence)
            if not sentence or len(local) > 1 or (branches and branches != local):
                continue
            if target == "contact":
                if not _BOOK.search(sentence):
                    continue
                if _QUALIFIED.search(sentence) and not _NEGATIVE.search(sentence):
                    continue
                # "Call to reserve in advance" is not a specified deadline.
                sentence = re.sub(r"提前(?=订[座位桌台]|预[约订定留])", "", sentence)
            elif _meal(sentence) != meal or _OTHER.search(sentence):
                if _NEGATIVE.search(sentence) and may_answer(q, sentence):
                    denied = True
                continue
            if _NEGATIVE.search(sentence):
                denied = True
            elif not (_DOUBT.search(sentence) or _LIMIT.search(sentence)):
                if target == "contact":
                    found.update(_phones(sentence))
                elif price := _price(sentence):
                    found.add(price)
    return found, denied


def values(question: str, text: str, *, merchant_name: str = "") -> set[str]:
    """Only complete values. A contradictory denial prevents use even within one passage."""
    if query := call_window.request(question, merchant_name=merchant_name):
        value = call_window.assess(query, text).value
        return {value} if value else set()
    found, denied = _scan(question, [text])
    return set() if denied else found


def conflict(question: str, entries: list[str], *, merchant_name: str = "") -> bool:
    if query := call_window.request(question, merchant_name=merchant_name):
        return call_window.conflict(query, entries)
    found, denied = _scan(question, entries)
    return len(found) > 1 or bool(found and denied)
