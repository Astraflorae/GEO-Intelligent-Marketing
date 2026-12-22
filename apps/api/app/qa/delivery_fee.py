"""Check exact food delivery charges against one complete restaurant policy."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING
import re

from app.qa.scope_support import (
    Reply, _CONFLICT, _compact, _neutral_context, _number, _quote, _reliable, _uncertain, _without_name,
)
from app.retrieval.evidence_builder import EvidenceHit

_FEE = r"(?:配送费|运费|外送费|送餐费)"
_CUE = re.compile(_FEE + r"|免配送|免费配送|包邮|免邮|配送附加|配送加收|配送收费")
_VALUE = r"(?:[1-9][0-9]{0,4}(?:\.[0-9]{1,2})?|0\.[0-9]{1,2}|[一二两三四五六七八九十]{1,3})"
_AMOUNT = _VALUE + "元"
_BASE = r"(?P<channel>外送|外卖|配送)?餐费"
_SPLIT_DIGITS = re.compile(r"(?<=[\d.一二两三四五六七八九十])\s+(?=[\d.一二两三四五六七八九十])")
_FREE = rf"(?:免(?:收)?{_FEE}|免费配送)"
_ASK = re.compile(
    rf"的?{_BASE}(?:恰好|正好|刚好)?(?:为|是|等于)?(?P<amount>{_AMOUNT})(?:时)?[,]?"
    rf"(?:是否|能否|可以|会)?(?:{_FREE}|(?:还|仍)?(?:需要|需|要)?(?:另付|支付|收取|收|付|交){_FEE}|"
    rf"{_FEE}(?:是|为|要)?多少(?:钱)?)(?:吗|呢)?"
)
_POLICY = re.compile(
    rf"的?{_BASE}(?P<op>满|达到|超过)(?P<limit>{_AMOUNT})(?:就|即可|可|则)?{_FREE}"
    rf"(?:[,;](?P<other>未满|不足|不超过)(?P<second>{_AMOUNT})(?:则)?"
    rf"(?:另收|加收|需付|收取|收)(?P<fee>{_AMOUNT}){_FEE})?"
)
_CONTEXT = {"配送费", "配送说明", "配送政策", "外送说明", "外卖说明", "运费"}


def request(question: str) -> bool:
    q = _compact(question)
    return bool("餐费" in q and "元" in q and _CUE.search(q))


def related(text: str) -> bool:
    text = _compact(text)
    return bool(_CUE.search(text) or re.search(r"(?:外送|配送|外卖|送餐).*(?:另收|另计|除外|例外|加收|不适用|仅限|范围)", text))


def _money(token: str) -> Decimal | None:
    return _value(token[:-1])


def _value(number: str) -> Decimal | None:
    if number.isascii():
        value = Decimal(number)
    elif number.startswith(("一十", "两十")):
        return None
    elif "十" in number:
        tens, units = number.split("十", 1)
        if not re.fullmatch("[二三四五六七八九]?", tens) or not re.fullmatch("[一二三四五六七八九]?", units):
            return None
        value = Decimal(_number(tens or "一") * 10 + _number(units or "0"))
    else:
        value = Decimal(_number(number))
    return value if value > 0 else None


def _terms(text: str, channel: str | None):
    rule = _POLICY.fullmatch(text)
    if not rule or rule["channel"] != channel or (limit := _money(rule["limit"])) is None:
        return None
    strict = rule["op"] == "超过"
    fee = None
    if rule["other"]:
        if strict != (rule["other"] == "不超过") or limit != _money(rule["second"]):
            return None
        fee = _money(rule["fee"])
        if fee is None:
            return None
    return limit, strict, fee


def reply(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("无法核实这笔餐费对应的配送费，请核对计费金额、门槛及地区或活动限制。")
    ask = _ASK.fullmatch(_without_name(question, name))
    if not ask or _SPLIT_DIGITS.search(question) or (amount := _money(ask["amount"])) is None:
        return unknown
    policies = {}
    for hit in hits:
        if not related(hit.content):
            continue
        if (not _reliable(hit) or hit.kind not in {"products", "faq"} or not _neutral_context(hit, _CONTEXT)
                or " ".join(hit.content.split()) != " ".join((hit.evidence or "").split())):
            return unknown
        if _SPLIT_DIGITS.search(hit.content):
            return unknown
        terms = _terms(_without_name(hit.content, name), ask["channel"])
        if not terms:
            return unknown
        policies.setdefault(terms, hit)
    if not policies:
        return unknown
    if len({(limit, strict) for limit, strict, _ in policies}) > 1 or len(
            {fee for _, _, fee in policies if fee is not None}) > 1:
        return "同一商家的配送费规则不一致，请先核对适用范围与生效时间。", [], _CONFLICT
    # A one-sided promise cannot establish how much a smaller order costs.
    limit, strict, fee = max(policies, key=lambda key: key[2] is not None)
    free = amount > limit if strict else amount >= limit
    if not free and fee is None:
        return _uncertain("只查到免配送费条件，未查到这笔餐费适用的收费说明。")
    result = "免收配送费" if free else f"需另付配送费 {fee} 元"
    threshold = "超过" if strict else "满"
    return _quote(policies[(limit, strict, fee)],
                  f"按餐费{threshold} {limit} 元免配送费的规则，餐费 {amount} 元时{result}。")


# A delivery estimate needs a matching menu price AND the same service's tariff.
_QUANTITY = r"(?:[1-9][0-9]?|[一二两三四五六七八九十]{1,3})"
_LENGTH = rf"(?:{_VALUE}|(?:0|[1-9][0-9]{{0,4}})\.[0-9]{{3}})"


def _distance_pattern(prefix=""):
    return rf"(?P<{prefix}distance>{_LENGTH})(?P<{prefix}unit>公里|千米|km|米)(?P<{prefix}half>半)?"


_DISTANCE = _distance_pattern()
_DISH = r"(?P<dish>[\u4e00-\u9fffA-Za-z0-9]{2,28}?)"
_ORDER = rf"(?:想|准备|打算)?(?:只|就)?(?:点|买|叫|订|要|下单)(?P<count>{_QUANTITY})份{_DISH}"
_LOCATION = r"送到|距离门店|距离店里|距门店|离门店|离店|离你们店|距店"
_PLACE = rf"(?:{_LOCATION})?{_DISTANCE}"
_ASK_FEE = (
    rf"(?:的)?(?:{_FEE}(?:是|为|要|需要)?多少(?:钱)?|(?:收|要|加收)多少{_FEE}|"
    rf"(?:能|可以)?{_FREE}|(?:送过来|送到家|配送|送上门)(?:得|要|还要|需要)?(?:另)?(?:加|付|收)多少(?:钱)?)"
    r"(?:呀|啊|呢|吗)?"
)
_BASKETS = (
    re.compile(rf"(?:我家|我这里|我这儿|这里)?{_PLACE}(?P<away>外)?,?{_ORDER}"
               rf"(?:,?(?:别的都不要|不点别的|不加别的))?,?{_ASK_FEE}"),
    re.compile(rf"{_ORDER},?{_PLACE}(?P<away>外)?,?{_ASK_FEE}"),
)
# Total price is a distinct intent. In particular "送过来要加多少钱" asks
# for the fee, not the bill. Require an explicit total and delivery distance.
_TOTAL = r"(?:一共|总共|总计|合计|共计|共|总价|一起算)"
_ASK_TOTAL = (
    rf",?(?:(?:连|含|包含|算上|加上)(?:{_FEE}|送过来的钱)(?:在内)?,?)?{_TOTAL}"
    r"(?:是|为|要|得|需要)?(?:付|支付|花)?多少(?:钱|元)?(?:呀|啊|呢)?"
)
_TOTAL_ORDER = (rf"(?:(?:我)?(?:想|准备|打算|要是|如果)?(?:只|就|一次|一单)?(?:点|买|叫|订|要|下单))?"
                rf"(?P<count>{_QUANTITY})份{_DISH}")
_MAP_READING = (rf"(?:(?:离店|离门店|距店)(?P<rough>{_QUANTITY})公里(?:多一点|出头|多),)?"
                r"地图上?(?:显示|标注|测得)(?:是|为)?")
_DESTINATION = rf"(?:{_MAP_READING}|配送|外送|{_LOCATION})?{_DISTANCE}"
_TOTAL_BASKETS = (
    re.compile(rf"(?:我家|我这里|我这儿|我们这儿|这里)?{_DESTINATION}(?P<away>外)?[,。]?"
               rf"{_TOTAL_ORDER}(?:送过来|送到家|送来)?{_ASK_TOTAL}"),
    re.compile(rf"{_TOTAL_ORDER},?{_DESTINATION}(?P<away>外)?{_ASK_TOTAL}"),
)
_PRICE = re.compile(
    rf"的?(?P<channel>外送|外卖|配送)(?:菜单(?:上)?)?的?{_DISH}(?:每份|单价)(?:为|是|售价)?"
    rf"(?P<price>{_AMOUNT})(?:/份)?"
)
_TARIFF = re.compile(
    rf"的?(?:距离|距|离)?(?:本店|门店|店铺|店)?{_DISTANCE}(?P<edge>以内|内|范围内)的?"
    rf"(?P<channel>外送|外卖|配送)(?:订单)?每单(?:收取|收|加收)(?P<fee>{_AMOUNT}){_FEE}[,;]"
    rf"(?:餐品|餐费|餐品金额|菜品金额)(?P<op>满|达到|超过)(?P<limit>{_AMOUNT})(?:就|即可|可|则)?{_FREE}"
)
# Unlike a delivery menu, an unqualified price supports only a conditional
# estimate. An included side does not establish a separate sale or unit price.
_MENU_PRICE = re.compile(
    rf"{_DISH}(?:每份|单价)(?:为|是|售价)?(?P<price>{_AMOUNT})(?:/份)?"
    r"(?:,含一(?:碗|份|杯|瓶|罐|个)(?:例汤|汤|热汤|清汤|小菜|米饭|饮料|饮品|茶|水|果汁))?"
)
_FLAT_TARIFF = re.compile(
    rf"(?:门店|店里)?(?:仅|只)?(?:配送|外送|送)(?:周边|方圆)?{_DISTANCE}"
    rf"(?:以内|内|范围内)(?:的)?(?:地址|订单|区域)?[,;]每单(?:收取|收|另收|加收)(?P<fee>{_AMOUNT}){_FEE}"
)
_DELIVERY_PRICE = re.compile(
    rf"{_DISH}的?(?P<channel>外送|配送|外卖)(?:价|价格|单价)(?:为|是|:)?每份(?P<price>{_AMOUNT})"
    r"(?:,点(?:一|1)份就(?:能|可)送|,含(?:米饭|餐盒|小菜|饮料)(?:和(?:餐盒|米饭|小菜|饮料))?)?"
)
_RADIUS_FEE = re.compile(
    rf"(?:配送|外送)距离(?:在|为)?{_DISTANCE}(?:以内|范围内|内)(?:\(含{_distance_pattern('edge_')}\))?"
    rf"[,;]每单(?:只?在餐费之外)?(?:收取|收|另收|加收)(?P<fee>{_AMOUNT}){_FEE}"
)
_STEPPED_FEE = re.compile(
    rf"(?:(?:外送|配送)(?:只|仅)?另收{_FEE}|{_FEE})[,;:]每单前{_DISTANCE}(?:内)?(?:收取|收|为)?(?P<fee>{_AMOUNT})"
    rf"[,;]超出(?:后|部分)?每(?:1|一)?公里(?:加收|加)(?P<extra>{_AMOUNT})[,;]"
    r"(?:不足|不满)(?:1|一)公里按(?:1|一)公里(?:算|计算|计费|计)"
)
_TOTAL_EXCEPTIONS = re.compile(
    r"起送|低消|最低消费|最低订单|加价|折扣|特价|另付|附加|优惠|满减|打包费|包装费|餐盒费|服务费|"
    r"(?:外送|配送|外卖|送餐|堂食|店内).*(?:价格|售价|单价|更贵|便宜|贵|涨|同价|另算)|"
    r"(?:不|暂停|只|限|仅|停止)(?:配送|外送|送)|(?:外送|配送|外卖|送餐)(?:范围|距离|半径|价|另|加)|"
    r"(?:每单|每份)(?:另|加|补|收|前)|(?:公里|千米|km|\d米)(?:内|外|以|只|不|另|加|起)|"
    r"每(?:一|1)?公里|超出部分|向上取整|四舍五入|不足(?:一|1)公里|配送上限|可送距离|最大配送"
)
_DISH_SCOPE = re.compile(r"店|堂食|外送|配送|外卖|外带|自取|平台|专享|限定|工作日|周[末一二三四五六日天]|特价|半价")
_PRICE_TOPICS = _CONTEXT | {"菜单", "商品", "产品及服务", "外送菜单", "外卖菜单", "菜品", "价格"}
_SPECIAL = re.compile(r"不含|不送|暂停|节假日|限时|限量|优惠|活动|折扣|满减|另加|另算|另计|门槛|起送|会员|仅限|除外|涨价|调价|售罄")


def basket_request(question: str) -> bool:
    q = _compact(question)
    return "份" in q and bool(_CUE.search(q) or re.search(r"送过来|送到家|送上门|配送.{0,6}多少钱", q)
                             or (re.search(_TOTAL, q) and re.search(r"送到|外送|外卖|配送|离店|距店|公里|千米|km|\d米", q)))


def _basket(q: str):
    return next((m for regex in _BASKETS if (m := regex.fullmatch(q))), None)


def _total_basket(q: str):
    return next((m for regex in _TOTAL_BASKETS if (m := regex.fullmatch(q))), None)


def basket_related(text: str, question: str, name: str = "") -> bool:
    body = _compact(text)
    if related(body) or (_SPECIAL.search(body) and re.search(r"外送|外卖|配送|送餐", body)):
        return True
    q = _without_name(question, name)
    total = _total_basket(q)
    if total and _TOTAL_EXCEPTIONS.search(body):
        return True
    ask = total or _basket(q)
    return bool(ask and ask["dish"] in body)


def _metres(match: re.Match, prefix: str = "") -> Decimal | None:
    number = match[prefix + "distance"]
    unit = match[prefix + "unit"]
    value = _value(number)
    if value is None:
        return None
    if match[prefix + "half"]:
        if "." in number or unit != "公里":
            return None
        value += Decimal("0.5")
    metres = value if unit == "米" else value * 1000
    # A rough estimate cannot replace the map reading or contradict it.
    if match.groupdict().get("rough"):
        low = _value(match["rough"])
        if low is None or not low * 1000 < metres < (low + 1) * 1000:
            return None
    return metres


@dataclass(frozen=True)
class _BasketTariff:
    radius: Decimal
    fee: Decimal
    channel: str | None = None
    limit: Decimal | None = None
    op: str | None = None
    extra: Decimal | None = None


def _basket_tariff(text: str, total: bool) -> _BasketTariff | None:
    parsers = (_TARIFF, _FLAT_TARIFF, _RADIUS_FEE, _STEPPED_FEE) if total else (_TARIFF,)
    tariff = next((m for p in parsers if (m := p.fullmatch(text))), None)
    if not tariff or (radius := _metres(tariff)) is None or (fee := _money(tariff["fee"])) is None:
        return None
    if tariff.re is _TARIFF:
        if (limit := _money(tariff["limit"])) is None:
            return None
        return _BasketTariff(radius, fee, tariff["channel"], limit, tariff["op"])
    if tariff.re is _STEPPED_FEE:
        if (extra := _money(tariff["extra"])) is None:
            return None
        return _BasketTariff(radius, fee, extra=extra)
    if tariff.re is _RADIUS_FEE and tariff["edge_distance"] and _metres(tariff, "edge_") != radius:
        return None
    return _BasketTariff(radius, fee)


def _charge(rule: _BasketTariff, distance: Decimal, amount: Decimal) -> tuple[Decimal, str] | None:
    if rule.extra is not None:
        # Round only the excess, never the whole trip or the individual meals.
        excess = max(distance - rule.radius, Decimal(0)) / 1000
        billed = excess.to_integral_value(rounding=ROUND_CEILING)
        fee = rule.fee + billed * rule.extra
        details = f"每单前 {(rule.radius / 1000).normalize():f} 公里收 {rule.fee} 元。"
        if billed:
            details += (f"超出 {excess.normalize():f} 公里按 {billed:f} 公里计，每公里加 {rule.extra} 元，"
                        f"加收 {billed * rule.extra} 元，配送费为 {fee} 元。")
        else:
            details += f"距离在首段内，配送费为 {fee} 元。"
        return fee, details
    if distance > rule.radius:
        return None
    free = rule.limit is not None and (amount > rule.limit if rule.op == "超过" else amount >= rule.limit)
    result = "免收配送费" if free else f"配送费为 {rule.fee} 元"
    tier = f"餐品{rule.op} {rule.limit} 元免配送费，" if rule.limit is not None else ""
    return Decimal(0) if free else rule.fee, f"适用范围为 {rule.radius.normalize():f} 米以内，{tier}本单{result}。"


def basket_reply(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    q = _without_name(question, name)
    total = _total_basket(q)
    ask = total or _basket(q)
    unclear = _uncertain("请核对配送距离、菜名、份数和适用的外送单价与运费规则。暂不能确认这笔费用。")
    if (not ask or _SPLIT_DIGITS.search(question) or (ask["away"] and "送到" not in q)
            or (total and _DISH_SCOPE.search(ask["dish"]))
            or _SPECIAL.search(q) or re.search(r"份|送到|加上|另点|还有|以及|再来", ask["dish"])):
        return unclear
    distance, count = _metres(ask), _value(ask["count"])
    if distance is None or count is None:
        return unclear
    prices, tariffs = {}, {}
    for hit in hits:
        text = _without_name(hit.content, name)
        if not basket_related(text, q):
            continue
        if (not _reliable(hit) or hit.kind not in {"faq", "products"} or _SPLIT_DIGITS.search(hit.content)
                or hit.content.strip() != (hit.evidence or "").strip()
                or not _neutral_context(hit, _PRICE_TOPICS) or _SPECIAL.search(text)):
            return unclear
        if tariff := _basket_tariff(text, bool(total)):
            tariffs.setdefault(tariff, hit)
        elif price := (_PRICE.fullmatch(text) or
                       (total and (_DELIVERY_PRICE.fullmatch(text) or _MENU_PRICE.fullmatch(text)))):
            unit = _money(price["price"])
            if unit is None or price["dish"] != ask["dish"]:
                return unclear
            prices.setdefault((price.groupdict().get("channel"), unit, price.re is _DELIVERY_PRICE), hit)
        else:
            return unclear
    if len(prices) > 1 or len(tariffs) > 1:
        return "发现不同的单价或配送条件，请先核对适用范围和生效时间。", [], _CONFLICT
    if not prices:
        return _uncertain("没有可核对的菜品外送单价，无法计算餐品小计和配送费。请核对菜名与外送菜单。")
    if not tariffs:
        return _uncertain("缺少适用的配送费规则，请确认配送距离、每单费用和免运费门槛。")
    (menu, unit, explicit_delivery), price_hit = next(iter(prices.items()))
    rule, policy_hit = next(iter(tariffs.items()))
    # A named channel's menu cannot be combined with another channel's tariff.
    # A bare per-serving delivery price can use a general per-order tariff.
    if ((rule.channel != menu and not (rule.channel is None and (menu in {"外送", "配送"} or explicit_delivery)))
            or price_hit.item_id == policy_hit.item_id):
        return unclear
    amount = count * unit
    charge = _charge(rule, distance, amount)
    if charge is None:
        return _uncertain("所问距离超出这条配送费规则的适用范围，不能据此计算运费或判断是否可送。")
    fee, details = charge
    conclusion = (f"按距离 {distance.normalize():f} 米、只点{ask['dish']}计算，餐品小计为 {count} 份 × {unit} 元"
                  f" = {amount} 元。{details}")
    if total:
        caveat = "若外送与门店标价相同，" if menu is None else ""
        if menu == "外卖" and rule.channel is None:
            caveat = "若外卖价和外送运费适用于同一订单，"
        conclusion = (caveat + conclusion + f"餐品和配送费合计约 {amount + fee} 元。"
                      "其他收费及实际可送情况请与门店确认。")
    selected = (price_hit, policy_hit)
    quotes = "\n".join(f"资料原文：“{h.content.strip()}”" for h in selected)
    return conclusion + "\n" + quotes, [h.item_id for h in selected], ""


# A minimum order concerns the food subtotal. It is distinct from free delivery.
_MINIMUM = re.compile(r"起送|凑(?:单|点|钱|够)")
_BOWLS = r"(?P<count>[1-9]\d?|[一二两三四五六七八九十])"
_DISH = r"(?P<dish>[\u4e00-\u9fff]{2,16})"
_SIZE = r"(?P<size>[小中大])碗"
_MIN_ASK = (
    re.compile(_BOWLS + _SIZE + r"的?" + _DISH + r"(?:够起送|能起送|达到起送价|够起送价)吗?"),
    re.compile(r"(?:我俩都想吃|想点|想吃)" + _SIZE + r"的?" + _DISH + r",就点这" + _BOWLS
               + r"碗能给送吗,还是得再凑点"),
)
_MIN_POLICY = re.compile(rf"(?:外送|外卖|配送)餐费满(?P<min>{_VALUE})元起送,配送费每单(?P<fee>{_VALUE})元")
_BOWL_PRICE = re.compile(rf"([小中大])碗({_VALUE})元")


def minimum_request(q: str) -> bool:
    q = _compact(q)
    return "碗" in q and bool(_MINIMUM.search(q))


def _bowls(q):
    return next((m for pattern in _MIN_ASK if (m := pattern.fullmatch(q))), None)


def minimum_related(text: str, question: str) -> bool:
    body = _compact(text)
    ask = _bowls(_compact(question))
    return bool(related(body) or "起送" in body or (ask and ask["dish"] in body and
                re.search(r"元|价格|折扣|售罄|限购|优惠|涨价|调价|不送|不支持|仅限", body)))


def minimum_reply(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("请核对餐品规格、数量、单价和起送条件。配送费不能直接当作餐品金额。")
    q = _without_name(question, name)
    ask = _bowls(q)
    if not ask or _SPLIT_DIGITS.search(question) or re.search(r"另|还要|加上|以及|再来|碗", ask["dish"]):
        return unknown
    prices, policies = {}, {}
    for hit in hits:
        if not minimum_related(hit.content, q):
            continue
        if (not _reliable(hit) or hit.kind not in {"faq", "products"} or _SPLIT_DIGITS.search(hit.content)
                or hit.content.strip() != (hit.evidence or "").strip() or not _neutral_context(hit, _PRICE_TOPICS)):
            return unknown
        body = _without_name(hit.content, name)
        if policy := _MIN_POLICY.fullmatch(body):
            terms = _value(policy["min"]), _value(policy["fee"])
            if not all(terms):
                return unknown
            policies.setdefault(terms, hit)
        elif body.startswith(ask["dish"]):
            options = {}
            for clause in body[len(ask["dish"]):].split(","):
                price = _BOWL_PRICE.fullmatch(clause)
                if not price or price[1] in options or not (amount := _value(price[2])):
                    return unknown
                options[price[1]] = amount
            if ask["size"] in options:
                prices.setdefault(options[ask["size"]], hit)
        else:
            return unknown
    if len(prices) > 1 or len(policies) > 1:
        return "单价或起送政策存在冲突，请先核对原文。", [], _CONFLICT
    if not prices or not policies:
        return unknown
    unit, menu = next(iter(prices.items()))
    (minimum, fee), policy = next(iter(policies.items()))
    count = _number(ask["count"])
    amount = count * unit
    status = "已达到" if amount >= minimum else "未达到"
    answer = (f"{ask['dish']}{ask['size']}碗，{count} 碗 × {unit} 元 = {amount} 元，"
              f"{status} {minimum} 元起送门槛。每单配送费另计 {fee} 元。配送地址与时段需另行确认。")
    return (answer + "\n" + "\n".join(f"资料原文：“{h.content.strip()}”" for h in (menu, policy)),
            [menu.item_id, policy.item_id], "")
