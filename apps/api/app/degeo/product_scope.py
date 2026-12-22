"""Scope narrow hardware claims to one product, one catalog entry and one attribute."""
from __future__ import annotations

import re
import unicodedata

from app.knowledge import warranty

MODEL_RE = re.compile(r"(?<![a-z0-9])(?!dpi\d)[a-z]+(?:-[a-z]*)?\d[\da-z-]*(?![a-z0-9])", re.I)
MOUSE = r"(?:无线|有线|蓝牙)?鼠标(?!垫|包|脚贴|接收器|充电器|配件)"
PRODUCT_NAME_RE = re.compile(r"插座|开关|转换器|排插|断路器|数据线|充电器|茶饮|套餐|" + MOUSE)
_UNCERTAIN = re.compile(r"不是|不属于|并非|不提供|不销售|不含|非无线|暂无|没有|未确认|可能|疑似|待核|已停售|仅适用|适配|兼容|不支持|已下架|不再|停售|不卖|无货")
_BOUNDARY = re.compile(r"[；;。！？!?\n]|了解更多|查看详情")
_DPI = re.compile(r"(?:DPI|分辨率)\s*(?:是|为|[:：])?\s*(\d{2,6})(?![\d.])|(?<![\d.])(\d{2,6})\s*DPI", re.I)
_SIZE = r"(?:[57五七]\s*号|(?<![a-z])AAA?(?![a-z]))"
_COUNT = r"[一二两三四五六七八九1-9]"
_CELLS = re.compile(
    rf"(?:用|需|配备|配有|装入?|使用|需要|安装|由|[:：]|(?:需|请|应)放入|(?:换|更换)电池时[，,]?\s*请?准备)"
    rf"\s*({_COUNT})\s*[节颗]\s*({_SIZE})?\s*(?:碱性|干)?电池", re.I)
_SIZE_FIRST = re.compile(
    rf"(?:(?:采用|使用|由|需要|需用)(?={_SIZE}(?:碱性|干)?电池)|电池(?:大小|规格|尺寸|型号)(?:为|是|:))"
    rf"({_SIZE})(?:(?:碱性|干)?电池(?:供电)?)?,"
    rf"(?:每只|每台|每个|每次|单只|每一只)(?:鼠标)?(?:须|需|要)?(?:装入?|安装|使用|用|需|需要)"
    rf"({_COUNT})节(?:电池)?$",
    re.I,
)
_NOT_POWER = re.compile(r"附送|随赠|包装|备用|附带|赠品|内含|礼品|套装|键盘|遥控|适用|建议|无需|并非|不应|切勿|请勿|不要|禁止|不得|不可|不能|不需|不用|不装|不适|非标|收纳|充电器|电池盒|接收器")
_SIZE_CUE = re.compile(rf"几号|多少号|{_SIZE}\s*(?:碱性|干)?电池|{_SIZE}(?:还是|或){_SIZE}", re.I)
_ASK_CELL_FORMAT = re.compile(
    r"电池(?:时|应该)?[,，、]?(?:该|应|需|要|得|挑|选|买|用|选择|挑选){0,4}"
    r"(?:什么|哪种|多大|哪个)?(?:规格|尺寸|大小|型号)")
_ALIAS = re.compile(rf"({_SIZE})\(({_SIZE})\)", re.I)
_INLINE_ALIAS = re.compile(rf"({_SIZE})(?:规格的?|型的?)({_SIZE})(?=(?:碱性|干)?电池)", re.I)
_SIZE_LOOKUP = {"五号": "5", "5号": "5", "AA": "5", "七号": "7", "7号": "7", "AAA": "7"}
_ACCESSORY = re.compile(r"鼠标(?:垫|包|脚贴|接收器|充电器|配件)|(?:的|配套)(?:电池|接收器|充电器)(?:售价|价格|卖|为)")


def product_claims(text: str, model: str) -> set[str]:
    """Accept an explicit name next to this exact model. Ignore adjacent accessories."""
    key = re.escape(model)
    name = PRODUCT_NAME_RE.pattern
    bindings = re.compile(
        rf"(?:{key}\s*(?:是|为|对应)\s*[\u4e00-\u9fff]{{0,12}}?|{key}\s+)(?P<after>{name})"
        rf"|(?P<before>{name})\s*{key}(?![a-z0-9-])", re.I)
    claims = set()
    for span in _BOUNDARY.split(text):
        if [m.casefold() for m in MODEL_RE.findall(span)] != [model.casefold()] or _UNCERTAIN.search(span):
            continue
        for match in bindings.finditer(span):
            claims.add(match["after"] or match["before"])
    return claims


def mouse_request(question: str) -> bool:
    return bool(re.search(r"鼠标|DPI|几节电池", question, re.I))


# A mode list, a storage location and a warranty period are different facts.
# Keep each complete answer in a single statement. A product heading may
# introduce a statement but two partial mode lists cannot be pooled.
_LOCATION_ASK = re.compile(r"收纳|收在|放在|放哪|藏在|藏哪|存放|放回|塞回|收好|收哪|在哪|哪里|哪儿|什么位置|哪个位置|什么地方|何处")
_MODE_ASK = re.compile(
    r"连法|连(?:接)?(?:上)?(?:电脑|笔记本|台式机)?的?(?:方式|模式|方法|类型|途径|办法)|"
    r"(?:几种|哪些|什么|如何|怎么).{0,6}(?:连接|连电脑|连上)|双模|蓝牙.{0,12}接收器")
_DIRECT_BT = re.compile(r"(?:直接(?:用|通过)?连(?:接)?蓝牙|直接(?:用|通过)?蓝牙连|蓝牙直连)")
_POWER_ASK = re.compile(r"(?:更?换|装)(?:干)?电池|(?:可更换|用)(?:干)?电池")
_VARIANT = re.compile(MODEL_RE.pattern + r"\s*(?:[+/._]|(?:pro|max|mini|plus|se|lite|ultra|air)\b)", re.I | re.ASCII)
_TERM_ASK = re.compile(r"多久|多长|几年|几个月|多少年|多少个月|期限|时长")
_OTHER_ASK = re.compile(
    r"价格|价钱|多少钱|售价|推荐|比较|差别|评价|口碑|兼容|版本|续航|重量|充电|供电|几节|几号|dpi|"
    r"分辨率|颜色|尺寸|按键|滚轮|保修范围|费用|免费|如何申请|怎么办|步骤|操作|配对|同时|几台|"
    r"多少台|几[个种]设备|售后地址|电话|收货|下单|签收|开票|激活|购买|起算|何时|保修卡|故障|换新|"
    r"延保|政策|多远|多长距离|范围|能否退|包换|是否包含|支持哪些系统|为何|为什么|怎么用")
_LIMITED = re.compile(
    r"二手|翻新|特供|会员|仅限|限于|限量|地区|境外|海外|国行|港版|升级版|标准版|直营|旗舰店|"
    r"本店|官网购买|线上|线下|另购|另售|可选|赠品|赠送|附赠|选购|加购|套装|键盘|耳机|"
    r"青春版|增强版|国内版|官翻|经销商|自营店|专卖店|境内|第三方|京东|天猫|"
    r"配件|附件|充电器|充电线|数据线|鼠标垫|鼠标包|脚贴|适配|兼容|试用|样机|版本|渠道|联名|"
    r"其他|其它|另一|别的|对比|相比|同款|同系列|新款|旧款|特价|促销|活动|预售|单买|搭配")
_DOUBTFUL = re.compile(
    r"不|并非|未|无(?:法|保修|质保|接收器|蓝牙)|没|禁止|暂|预计|据说|听说|"
    r"疑似|可能|待核|待定|据称|传闻|错误|误写|假如|如有|如果|建议|似乎|尚待|示例|例如|"
    r"或许|也许|大概|假设|待确认|存在争议|旧版|原先|仅适用|只适用|"
    r"除外|另计|以.+为准|停售|下架|请勿|取消|失效|无效|作废|已停")
_DENIED = re.compile(r"不(?:再|能|可|支持|具备|提供|含|在|是|享|带|设|保|收纳|存放)|并非|未(?:提供|配备|支持|设)|没有|无(?:法|保修|质保|接收器|蓝牙)|已停|取消|失效|作废")


def _detail_kind(question: str) -> str:
    q = warranty.normal(question)
    if "鼠标" not in q or len(MODEL_RE.findall(q)) != 1:
        return ""
    if "接收器" in q and _LOCATION_ASK.search(q):
        return "storage"
    if _ACCESSORY.search(q):
        return ""
    if "充电" in q and _POWER_ASK.search(q):
        return "power"
    if warranty.TERM.search(q) and _TERM_ASK.search(q):
        return "warranty"
    if _DIRECT_BT.search(q):
        return "direct_bt"
    if _MODE_ASK.search(q):
        return "modes"
    if "电池" in q and _sized(q):
        return "cells"
    return ""


def detail_request(question: str) -> bool:
    """Route also ambiguous requests to the stricter evidence check."""
    return bool(_detail_kind(question))


_SUBJECT_LEAD = re.compile(
    r"^(?:请问|我?想问一下|想给|给|把|刚拆开|我?刚买的|我?已(?:经)?下单了|我?在你家下单|你们卖的|购买|买|"
    r"你们家的|掀开|揭开|打开|拉开|推开|翻开|将|每只|每台|本店(?:销售的|在售的)?)"
)
# Only remove a complete predicate before the family. In particular, a
# comparison cannot be resolved by accepting a suffix of a longer name.
_SERIES_LEAD = re.compile(
    r"^(?:我?(?:打算|准备|刚刚|刚|想|要|计划)?(?:在你们?家|在贵店)?(?:购买|买|购入|下单)(?:了|的)?"
    r"|我?(?:打算|准备|想|要|计划)?(?:带着|带上|携带)|(?:外出|出门|出差)前(?:把|将)|本店为)"
)
_SUBJECT_PREDICATE = {
    "cells": r"的?(?:电池|需|要|用|使用|采用|安装|装入|由|请|每只|无需|不)",
    "modes": r"的?(?:支持|连接|采用|提供|可|能|需|既|通过|只|仅|不|没有)",
    "storage": r"的?(?:唯一的?|随附|随机附带的?|配套的?|usb|微型|无线|接收器|底部|底面|尾部|不|没有)",
    "warranty": r"(?:在本店|的|整机|本体|主机|享受|享有|提供|从|自|不|没有)",
}
_OTHER_DEVICE = re.compile(r"键盘|耳机|显示器|遥控|触控板|麦克风|打印机|摄像|手柄|音箱|平板|手表|手机|移动电源|转接头|充电座")


def _family(text: str) -> str:
    """Only compare standalone names, never treat a store description as a family."""
    value = warranty.normal(text).replace(" ", "")
    match = MODEL_RE.search(value)
    if not match:
        return ""
    prefix = value[:match.start()]
    if "系列" in prefix:
        # Explicit series names may follow context in an earlier clause.
        # Retain the *entire* series, even when the category precedes the SKU.
        lead = prefix.rsplit(",", 1)[-1]
        name = _SERIES_LEAD.sub("", lead) if _SERIES_LEAD.match(lead) else _SUBJECT_LEAD.sub("", lead)
        labelled = re.fullmatch(r"(?:无线鼠标)?([\u4e00-\u9fff]{1,10}系列)(?:无线鼠标)?", name)
        return labelled[1] if labelled and "鼠标" not in labelled[1] else ""
    name = _SUBJECT_LEAD.sub("", prefix)
    name = re.sub(r"(?:无线|蓝牙|有线)?鼠标$", "", name)
    if (not re.fullmatch(r"[\u4e00-\u9fff]{2,8}", name)
            or re.search(r"型号|鼠标|这款|那款|这只|商品|产品|我的|这台|那个|系列|一款|的|下单|看中|"
                         r"在售|购入|购买|买|所售|数码|外设|店|为$", name)):
        return ""
    return name


def _other_family(question: str, source: str) -> bool:
    name = _family(question)
    offered = _family(source)
    if "系列" in question:
        return not name or name != offered
    return bool(name and offered and name != offered)


def _subject_pattern(question: str, model: str) -> str:
    """Exact subject, used only for interpreting a whole product statement."""
    sku = re.escape(model)
    family = re.escape(_family(question))
    category = "无线鼠标" if "无线鼠标" in question else r"(?:无线)?鼠标"
    first = rf"{family}(?:{sku}{category}|{category}{sku})"
    if family.endswith("系列"):
        return rf"(?:{first}|{category}{family}{sku})"
    return first


def _named_subject(question: str, span: str, kind: str) -> re.Match | None:
    """Resolve a category omitted in a product note only via a full family + code.

    A matching code alone, a family-name suffix, or a reference to a
    peripheral bearing that code cannot grant the device's identity.
    """
    q = warranty.normal(question).replace(" ", "")
    sku = MODEL_RE.search(q)
    if (not sku or not re.match(MOUSE, q[sku.end():]) or q[sku.end():].startswith(("有线", "蓝牙"))
            or _OTHER_DEVICE.search(span)
            or len(MODEL_RE.findall(span)) != 1 or warranty.models(span) != {sku[0]}):
        return None
    family = _family(q)
    if not family:
        return None
    subject = re.match(rf"(?:每只|每台|本店(?:销售的|在售的)?)?{re.escape(family + sku[0])}", span)
    if subject and re.match(_SUBJECT_PREDICATE[kind], span[subject.end():]):
        return subject
    return None


def _introduced_statements(text: str, kind: str) -> str:
    """Allow a product heading to introduce one complete operating instruction."""
    if (kind not in {"cells", "modes"} or "。" not in text or len(text) > 480
            or len(MODEL_RE.findall(text)) != 1 or "\n" in text or "\r" in text):
        return text
    normalized = unicodedata.normalize("NFKC", text).casefold()
    compact = re.sub(r"[ \t]", "", normalized)
    if kind == "cells":
        inventory = (r"(?:[|,:]?(?:包装(?:清单|内有|内含|包含)|随盒附带)[:：]?)"
                     r"(?:鼠标|主机|迷你|微型|usb|接收器|说明书|保修卡|、|和|及|,){1,15}")
        # Only a neutral inventory is elided. Do not attach a later number
        # to a size (or a different model) from an earlier sentence.
        return re.sub(rf"(?<=鼠标){inventory}。(?=电池(?:请)?自备,(?:需|请)?装入)", ",", normalized)
    joined = re.sub(r"((?:支持|提供)(?:三|3)种连接(?:模式|方式)?)。(?=[^。;?!\n]{1,100}有线)", r"\1,", compact)
    return joined if joined != compact else text


_RF = re.compile(r"(?<![\d.])2\.4g(?:hz)?(?:无线)?(?:usb(?:-[ac])?)?(?:微型|nano)?接收器|接收器\(?2\.4g(?:hz)?\)?")
_BT = re.compile(r"蓝牙(?!鼠标|耳机)|bluetooth")
_MODE_LINK = re.compile(r"支持|采用|连法|配对|通过|可用|能用|双模|单模|连接")
_MODE_START = re.compile(
    r"[,的:]*(?:既|可以?|能|是|为|仅|只|有|使用|选用|提供|采用|支持的?|通过|利用|插入|"
    r"插上|用|连接|连法|办法|方法|方式|模式|无线|电脑|两种|一种|包括|分别|双模|单模|"
    r"配套的?|随附的?|usb|[:(,]){0,14}"
    r"(?:蓝牙|bluetooth|2\.4g)")
_JOIN_MODES = re.compile(
    r"(?:\d(?:\.\d)?)?(?:连接|配对)?(?:电脑)?"
    r"(?:,?(?:还|也|亦|又)|、|和|及|与|或(?:者)?|以及|[+/])"
    r"(?:可以?|能|支持|通过|使用|插入|插上|用|配套的?|随附的?|usb){0,6}")


_TRIPLE = r"(?:(?:三|3)种连接(?:方式|模式)?|三模)"
_WIRED = re.compile(r"(?:插上|接入|插入)(?:随附的?|随盒的?|配套的?)?usb数据线(?:切到|切换到|进入)(?:usb)?有线模式")


def _direct_bluetooth(question: str, text: str):
    """A question about receiver-free Bluetooth requires an explicit direct link.

    Never infer this from a list of connection modes or copy a sibling SKU's
    capabilities. Only a labelled two-item contrast may omit the second family.
    """
    q = _SERIES_LEAD.sub("", question.replace(" ", ""))
    model = MODEL_RE.search(q)[0]
    family = _family(q)
    subject = _subject_pattern(q, model)
    context = r"(?:(?:我的?)?(?:笔记本|电脑)(?:没有?(?:空的|多余的)?usb(?:接)?口了?|有蓝牙|支持蓝牙),)?"
    if not re.fullmatch(rf"{context}(?:请问)?{subject},?(?:能否|可不可以|能|可以|支持|是否支持)?(?:不插(?:usb)?接收器)?(?:通过|用)?"
                        rf"{_DIRECT_BT.pattern}(?:接)?(?:电脑|笔记本)?(?:吗|么|吧)?\??", q):
        return
    direct = (r"(?:还|也)?(?:支持|可|可以|能)(?:通过|使用|用)?(?:蓝牙直连|直接连(?:接)?蓝牙)(?:电脑|笔记本)?"
              r"(?:,(?:打开|开启)(?:电脑|笔记本)?蓝牙(?:搜索)?配对(?:即可)?)?"
              r"(?:,(?:全程)?(?:不用|无需|不必)插入?(?:usb)?接收器)?")
    no_receiver = rf"支持蓝牙(?:和(?:{_RF.pattern})两种连接方式)?,(?:使用)?蓝牙(?:连接)?时无(?:需|须)插入?(?:usb)?接收器"
    receiver_required = rf"(?:仅|只)支持(?:通过)?(?:随附的?|配套的?)?(?:{_RF.pattern})连接,不支持蓝牙(?:直连)?"
    no_bluetooth = rf"(?:用不了|不支持)蓝牙(?:直连)?,(?:必须|需要)插[上入]?(?:配套的?|随附的?)?(?:{_RF.pattern})才?能?连接(?:电脑)?"
    for unit in re.findall(r"[^。；;！!？?\n]+[？?]?", text):
        norm = warranty.normal(unit)
        if model not in warranty.models(norm) or _LIMITED.search(norm) or _other_family(q, norm):
            continue
        span = norm.replace(" ", "")
        if len(span) > 240:
            continue
        codes = MODEL_RE.findall(span)
        if codes == [model]:
            header = re.match(subject, span)
        elif (family.endswith("系列") and len(codes) == 2 and codes[1] == model and codes[0] != model
              and warranty.models(norm) == set(codes)):
            # The sibling's own clause must be complete and neutral with
            # respect to the second SKU; do not inherit any of its features.
            header = re.match(rf"{re.escape(family + codes[0])}(?:无线鼠标)?(?:仅|只)?支持"
                              rf"(?:蓝牙|(?:usb)?接收器)连接,{re.escape(model)}(?:无线鼠标)?", span)
        else:
            continue
        if not header:
            continue
        body = span[header.end():].lstrip(",")
        if re.fullmatch(direct, body) or re.fullmatch(no_receiver, body):
            yield "direct-bt"
        elif re.fullmatch(receiver_required, body) or re.fullmatch(no_bluetooth, body):
            yield "receiver-required"
        elif re.search(r"(?:不(?:能|可|支持)|无法).{0,6}蓝牙|仅支持接收器连接", body):
            yield None


def _three_modes(body: str) -> bool:
    """Require a complete three-mode list. A charging cable alone is not a data mode."""
    if "有线" not in body or not re.search(_TRIPLE, body):
        return False
    body = _WIRED.sub("usb有线", body)
    body = re.sub(r",随(?:盒|附)(?:的)?(?:usb)?数据线支持有线(?:操作|连接)$", "", body)
    listing = re.fullmatch(rf"[,的:]*(?:支持|提供|可用)(?:{_TRIPLE}[:,]?(.+)|(.+?){_TRIPLE})", body)
    if not listing:
        return False
    tokens = re.split(r"(?:、|,|和|以及|及|与|[+/])", listing[1] or listing[2])
    modes = set()
    for token in tokens:
        token = re.sub(r"^(?:(?:办公|游戏)时?)?(?:也能|还可|可用|可选|使用)?", "", token)
        if _BT.fullmatch(token):
            modes.add("bt")
        elif _RF.fullmatch(token):
            modes.add("rf")
        elif token == "usb有线":
            modes.add("usb")
    return len(tokens) == len(modes) == 3


def _modes(body: str) -> str:
    # Receiver first is common in instructions. Move the frequency only
    # when an explicit link to the wireless connection immediately follows.
    if _three_modes(body):
        return "bluetooth+2.4g-receiver+usb"
    body = re.sub(r"(?:usb(?:-[ac])?)?接收器(?:进行|走|实现|建立)的?(2\.4g(?:hz)?)无线连接", r"\1接收器连接", body)
    body = re.sub(r"(?<![\d.])(2\.4g(?:hz)?)的?(?:usb)?(?:无线)?接收器", r"\1接收器", body)
    body = re.sub(r"^(,?)(?:只有|仅有)一种连接方式,(?:需|须|需要)(?:插入|使用)", r"\1仅支持使用", body)
    body = re.sub(r"直接与(?:电脑|笔记本)(?=蓝牙配对)", "", body)
    body = re.sub(r"^,?短按(?:底部)?模式键,可在(.+)之间切换$", r"支持\1", body)
    if not _MODE_START.match(body) or not _MODE_LINK.search(body):
        return ""
    if re.search(r"收纳|存放|插槽|包装|备用|三模|[三3]种|wi-?fi|有线|充电|转接|另配|适用|丢失|购买|赠|需配|接口|切换器", body):
        return ""
    bt, rf = _BT.search(body), _RF.search(body)
    single = bool(re.search(r"单模|一种|唯一", body))
    if bt and rf and not single:
        # 仅支持 A 和 B limits the complete list, not the first mode.
        first, second = sorted((bt, rf), key=lambda m: m.start())
        if _JOIN_MODES.fullmatch(body[first.end():second.start()]):
            return "bluetooth+2.4g-receiver"
    exclusive = re.search(r"仅(?:能|可|有|支持|限)|只(?:能|有|支持|可)", body)
    if (single or exclusive) and not re.search(r"双模|两种", body):
        if bt and "接收器" not in body and "2.4g" not in body:
            return "bluetooth"
        if rf and not bt:
            return "2.4g-receiver"
    return ""


_BASE = r"(?:底部|底面|底侧|底盖)"
_BACK_COVER = r"(?:鼠背|背部|背面)(?:上)?的?磁吸(?:式)?(?:上盖|顶盖|盖板|盖)"
_PLACES = {
    "bottom-power-switch": rf"{_BASE}的?(?:(?:紧挨|靠近|紧靠|挨着)电源开关|电源开关(?:旁边?|边上?))",
    "under-magnetic-back-cover": rf"{_BACK_COVER}(?:下方|下|内侧)",
    "battery-bay": r"电池[仓舱]",
    "bottom": _BASE,
    "tail": r"(?:尾部|尾端|后端)",
    "under-cover": r"(?:上盖|顶盖)(?:下方|下|内侧)",
}
_SLOT = r"(?:的)?(?:专用|小|磁吸|收纳|接收器|隐藏式)*(?:槽位|凹槽|卡槽|槽|仓|格|盒|插槽|抽屉)"
_INSIDE = rf"(?:内|中|里面|里)?(?:{_SLOT})?(?:内|里|中)?"
_EXPOSED = r"(?:外侧|外露)"
_TAIL = r"(?:尾端|尾部|后端|后部)"
_SURFACE = r"(?:底部|底面|底侧)"
_EXTERNAL_SLOT = (
    rf"{_SURFACE}的?{_EXPOSED}(?:设有|配有|有)(?:usb)?接收器{_SLOT}$",
    rf"接收器(?:{_SLOT})?(?:吸附在|放在|收在|收纳在|位于|在)(?:鼠标|机身)?的?{_SURFACE}的?{_EXPOSED}{_SLOT}(?:内|中|里)?$",
    rf"{_SURFACE}的?{_EXPOSED}{_SLOT}(?:内|中|里)(?:可|可以|能)(?:找到|取出|收纳)(?:usb)?接收器$",
)
_TAIL_SLOT = (
    rf"接收器{_SLOT}(?:位于|在)(?:鼠标|机身)?的?{_SURFACE}(?:靠近|接近)?{_TAIL}的?{_EXPOSED}$",
    rf"{_SURFACE}(?:靠近|接近)?{_TAIL}(?:设有|有)个?{_EXPOSED}{_SLOT},(?:可|能)直接(?:卡入|放入|收纳)(?:usb)?接收器$",
)


def _storage(body: str, *, opened_lid: bool) -> str:
    # A cover-opening instruction may name the same receiver twice. Do not
    # conflate two independent storage locations or two receivers.
    body = re.sub(rf"({_TAIL}),(?:[掀打揭]开|掀起){_TAIL}的?(?:软胶|橡胶)?盖即可把接收器插入卡槽$", r"\1", body)
    if body.count("接收器") != 1 or re.search(r"包装|备用|附近|丢失|保护套|转接|充电|或|也可", body):
        return ""
    body = re.sub(r"接收器(?:出厂时)?(?:已插入|预放在|预先放在)", "接收器放在", body)
    body = body.replace("接收器收纳口设在", "接收器收纳槽在")
    if re.fullmatch(r"(?:翻过来,)?(?:就能|可|可以)?(?:看见|看到)(?:鼠标)?(?:底面|底部)的?专用收纳槽,"
                    r"(?:把|将)(?:usb)?接收器(?:从电脑上?拔下来?)?(?:插进去|插入槽中|放进去)(?:即可)?", body):
        return "bottom-slot"
    if (opened_lid
            and re.fullmatch(r"的?磁吸(?:式)?(?:上盖|顶盖),滚轮(?:后方|后面)(?:设有|有)(?:一个|个)?"
                             r"(?:usb)?接收器(?:收纳槽|卡槽)", body)):
        return "behind-wheel-under-magnetic-cover"
    if re.search(rf"接收器放在(?:鼠标)?{_SURFACE}电池盖内,收纳槽紧挨电池(?:正|负)极$", body):
        return "battery-bay"
    if re.search(_EXPOSED, body):
        # An exposed slot on the mouse itself is different from an
        # external battery-bay edge or a covered internal compartment.
        if re.search(r"电池|舱|电脑|盒子|拓展|扩展|底座|外壳|皮套|键盘|掌托", body):
            return ""
        if re.search(rf"{_SURFACE},?电源开关旁(?:边)?有外露的?(?:usb)?接收器{_SLOT}(?:,|$)", body):
            return "bottom-power-switch"
        for key, patterns in (("bottom-tail-exposed", _TAIL_SLOT), ("bottom-exposed", _EXTERNAL_SLOT)):
            if any(re.search(pattern, body) for pattern in patterns):
                return key
        return ""
    # Resolve "盖下" only when the same sentence explicitly identifies that lid.
    if re.search(rf"(?:揭开|掀开|打开|取下)(?:鼠标|机身)?{_BACK_COVER},(?:随附的?|配套的?)?"
                 rf"(?:usb)?接收器就?(?:在|位于|收在|放在)(?:该|此)?盖(?:下方|下|内侧){_SLOT}(?:内|中|里)?$", body):
        return "under-magnetic-back-cover"
    # Both directions are common in manuals: "接收器放在…" / "打开…取出接收器".
    for key, place in _PLACES.items():
        if re.search(rf"接收器(?:{_SLOT}|的收纳位置|的存放位置)?就?(?:收纳|存放|放置|收|放|藏|位|装)?"
                     rf"(?:在|于|入|进|回|:)(?:鼠标|机身)?的?(?:底部的?)?{place}{_INSIDE}(?:$|[,。])", body):
            return key
        if re.search(rf"{place}(?:内|中)?(?:设有|配有|有)(?:usb|无线)?接收器{_SLOT}$", body):
            return key
        if re.search(rf"{place}{_INSIDE},?(?:就|即)?(?:可以|能|可)?(?:在里面(?:{_SLOT})?中?)?"
                     rf"(?:找到|看[到见]|取出|收纳|放入|存放|放着|藏着|装有|放有)(?:usb|无线)?接收器$", body):
            return key
    return ""


_WHOLE = r"(?:整机|本体|主机)"
_SERVICE = r"(?:保修|质保)(?:期限|时长|时间|总期|期|服务)?"
_POLICY = rf"{_WHOLE}的?{_SERVICE}"
_OFFERS = r"(?:享受|享有|提供|有|可享|可享受)"
_DURATION = re.compile(r"([1-9]\d{0,2}|[一二两三四五六七八九十]{1,3})(年半|年|个月)|半年")
_PURCHASE_START = re.compile(r"(?:自|从)?(?:购买|购入|购机)(?:之日|当日|当天|日)(?:算起|起算|起|开始计算)")
_SIGNED_START = re.compile(r"(?:自|从)?(?:订单)?签收(?:之日|当日|当天|日)(?:算起|起算|起|开始计算)")
_ASK_START = re.compile(r"(?:从|自)(?:哪天|哪一天|什么时间|什么时候)(?:算|起)")
_OTHER_START = re.compile(r"签收|交货|下单|开票|收货|付款|发货|激活|出厂|注册|发票|随货|保修卡|生效|延保|续保|换新|"
                          r"20\d\d(?:年|[./-]\d)|\d{1,2}月(?!个)|去年|今年|本月|上月")


def _whole_term(body: str) -> str:
    # Consume the entire statement. Do not read a return window, an extended
    # warranty, or a component term as the standard whole-device policy.
    body = re.sub(r"([1-9]\d?)\.5年", r"\1年半", body)
    lengths = list(_DURATION.finditer(body))
    if len(lengths) != 1:
        return ""
    length = lengths[0]
    statement = body[:length.start()] + "#" + body[length.end():]
    if not re.fullmatch(rf"[,的:]*(?:{_OFFERS}?(?:{_POLICY}(?:为|是|:|有)?#|#的?{_POLICY})"
                        rf"|{_WHOLE}{_OFFERS}#的?{_SERVICE})", statement):
        return ""
    if length[0] == "半年":
        return "6mo"
    n = warranty._number(length[1])
    months = n * (1 if length[2] == "个月" else 12) + (6 if length[2] == "年半" else 0)
    return f"{months}mo" if n and 0 < months <= 240 else ""


def _purchase_term(prefix: str, body: str, require_purchase: bool) -> str:
    """Bind the start event to the same whole-device policy as the duration."""
    if _OTHER_START.search(prefix + body):
        return ""
    anchors = _PURCHASE_START.findall(prefix) + _PURCHASE_START.findall(body)
    if not anchors:
        return "" if require_purchase else _whole_term(body)
    if len(anchors) != 1:
        return ""
    # A leading time adverb must modify the product statement directly.
    # Do not drop a preceding return policy or a separate validity period.
    if _PURCHASE_START.search(prefix):
        if not re.fullmatch(rf"{_PURCHASE_START.pattern},[\w·]{{0,32}}", prefix):
            return ""
    else:
        anchor = _PURCHASE_START.search(body)
        before, after = body[:anchor.start()], body[anchor.end():]
        if not after:
            before = before.rstrip(",")
        else:
            if not re.fullmatch(rf"[,的:]*(?:{_WHOLE}|{_OFFERS}|{_POLICY}(?:为|是|:)?)?", before):
                return ""
            after = re.sub(r"^,?(?:共计?|合计)?", "", after)
        body = before + after
    return _whole_term(body)


def _warranty_claim(question: str, prefix: str, body: str) -> str:
    """Keep the warranty clock distinct from the exchange period and other clocks."""
    signed = bool(_SIGNED_START.search(body))
    if (_PURCHASE_START.search(question) and signed) or (_SIGNED_START.search(question) and not signed):
        return ""
    if "换货" in question:
        # A preceding exchange window is not an extra warranty. Only
        # accept an explicit inclusion of the very same interval.
        days = re.search(r"(\d{1,3})天(?:内)?换货", question.replace(" ", ""))
        included = re.search(r",前(\d{1,3})天的?(?:质量问题)?换货期(?:包含|计算)在内$", body)
        if not days or not included or days[1] != included[1]:
            return ""
        body = body[:included.start()]
    body = re.sub(r"^,?(?:售后说明:|在本店的|本店售出的商品)", "", body)
    body = re.sub(r",请保留购买凭证$", "", body)
    # Bound the coverage period to the whole-device term. A return,
    # exchange or extended service window never satisfies this grammar.
    body = re.sub(rf"^,?(?P<start>{_SIGNED_START.pattern}),(?P<term>{_DURATION.pattern})内"
                  rf"(?:都)?(?:能|可以?)?享受(?P<policy>{_POLICY})$", r"\g<start>提供\g<term>\g<policy>", body)
    body = re.sub(rf",(?:保修|质保)期(?={_SIGNED_START.pattern}$)", ",", body)
    # Both anchors obey the same duration grammar. Preserve the event in
    # the resulting value so equal durations with different clocks clash.
    normalized = _SIGNED_START.sub("自购买日起", body)
    require_start = bool(_PURCHASE_START.search(question) or _ASK_START.search(question) or signed)
    term = _purchase_term(prefix, normalized, require_start)
    if term and signed:
        return term + "@signed"
    if term and _ASK_START.search(question):
        return term + "@purchase"
    return term


_POWER_CUE = re.compile(r"电池|充电|供电|插线|usb(?:-[ac])?(?:数据)?线", re.I)


def _power_claims(question: str, text: str):
    """Require an affirmative description of how the mouse itself is powered.

    A bare denial, an accessory in the box or a loose cable is insufficient.
    Do not discard extra clauses that may introduce an alternative power source.
    """
    q = _SERIES_LEAD.sub("", question.replace(" ", ""))
    model = MODEL_RE.search(q)[0]
    subject = _subject_pattern(q, model)
    charge = r"(?:插线|插电|插usb线|用usb线)?充电"
    replace = r"(?:更?换|装|用)(?:干)?电池"
    if not re.fullmatch(rf"(?:请问)?{subject}(?:没电(?:时|了|后))?,?是?(?:{replace}(?:的)?[、,]?还是(?:得|要)?{charge}"
                        rf"|{charge}的?,?还是(?:得|要)?{replace})(?:呀|啊|呢|吗)?\??", q):
        return
    dry = (rf"(?:没电时,)?(?:打开(?:底盖|电池盖),?)?(?:换上|装入|使用|更换|采用|由|用)"
           rf"{_COUNT}节(?:新的?)?(?:{_SIZE})(?:碱性)?干电池(?:供电|即可|就行)?"
           rf",(?:这款|机身|鼠标)?(?:没有充电接口|(?:不能|不支持)(?:插线|插电)?充电)")
    internal = (r"内置(?:可充电)?锂电池,(?:使用|通过|用)(?:usb(?:-?[ac])?|type-c)(?:数据线|线|接口)充电"
                r"(?:,(?:无需|不需)(?:更?换|装|使用)干电池)?")
    answers = set()
    for span in warranty.normal(text).replace(" ", "").split("。"):
        header = re.match(subject, span)
        if not _POWER_CUE.search(span):
            if span and (not header or _LIMITED.search(span) or _DOUBTFUL.search(span) or _OTHER_DEVICE.search(span)):
                return
            continue
        if not header or _other_family(q, span) or len(span) > 200 or _LIMITED.search(span.replace("数据线充电", "")):
            return
        body = span[header.end():].removeprefix(",")
        if re.fullmatch(dry, body, re.I):
            answers.add("replace-dry")
        elif re.fullmatch(internal, body):
            answers.add("charge-built-in")
        else:
            return
    yield from answers


def _detail_claims(question: str, text: str):
    kind = _detail_kind(question)
    q = warranty.normal(question)
    if not kind or _LIMITED.search(q) or _VARIANT.search(q):
        return
    if kind == "cells":
        yield from _cell_claims(q, text)
        return
    if kind == "direct_bt":
        yield from _direct_bluetooth(q, text)
        return
    if kind == "power":
        yield from _power_claims(q, text)
        return
    ask = _SERIES_LEAD.sub("", q) if "系列" in q else q
    if kind == "warranty":
        ask = _PURCHASE_START.sub("", _SIGNED_START.sub("", ask))
        ask = re.sub(r"^我?在你家下单了?", "", ask)
    if _OTHER_ASK.search(ask):
        return
    if kind in {"modes", "storage"} and re.search(r"电池(?!仓|舱)|哪里买|在哪买|保修|质保", q):
        return
    if kind == "warranty" and (re.search(r"接收器|电池|蓝牙|连接|零件|部件|包修|外壳", q)
                               or _OTHER_START.search(ask) or len(_PURCHASE_START.findall(q) + _SIGNED_START.findall(q)) > 1):
        return
    if kind == "storage" and _MODE_ASK.search(q):
        return
    model = MODEL_RE.search(q)[0]
    sku = re.escape(model)
    name = re.search(r"(?:无线|有线|蓝牙)?鼠标" if kind == "storage" else MOUSE, q)
    if not name or warranty.models(q) != {model}:
        return
    mouse = r"(?:无线|有线|蓝牙)?鼠标" if name[0] == "鼠标" else name[0]
    binding = re.compile(rf"(?:{sku}(?:是|为|型|款|这款|型号的|双模|三模)?{mouse}|{mouse}(?:型号为?)?{sku})")
    for unit in re.findall(r"[^。；;！!？?\n]+[？?]?", _introduced_statements(text, kind)):
        sentence = warranty.normal(unit)
        if (len(sentence) > 240 or "?" in sentence or _VARIANT.search(sentence) or warranty.models(sentence) != {model}
                or len(MODEL_RE.findall(sentence)) != 1 or _other_family(q, sentence)):
            continue
        span = sentence.replace(" ", "")
        match = binding.search(span) or _named_subject(q, span, kind)
        if not match and _family(q).endswith("系列"):
            match = re.match(_subject_pattern(q, model), span)
        if not match and kind == "modes" and name[0] == "无线鼠标" and "无线连接" in span:
            # A manual may call it simply a mouse when describing both
            # wireless modes. Never infer a radio from the model alone.
            match = re.search(rf"{sku}鼠标(?!垫|包|接收器|脚贴|充电器|配件)", span)
            if match and "无线连接" not in span[match.end():]:
                continue
        if not match:
            continue
        body = span[match.end():]
        # Ignore store attribution only when attached directly to this
        # product. A channel restriction or an optional add-on still vetoes.
        checked = span
        if kind == "warranty" and _SIGNED_START.search(body):
            checked = re.sub(r"^本店(?:销售的)?", "", checked)
            checked = re.sub(rf"(?<={sku})在本店的(?=整机)", "", checked)
            checked = re.sub(r"(?<=鼠标),本店售出的商品(?=从|自)", "", checked)
        if kind == "modes" and _three_modes(body):
            checked = span[:match.end()]
        if _LIMITED.search(checked):
            continue
        if _DOUBTFUL.search(span):
            if _DENIED.search(body) and (
                (kind == "modes" and (_BT.search(body) or "接收器" in body)) or
                (kind == "warranty" and re.search(_WHOLE, body) and warranty.TERM.search(body)) or
                (kind == "storage" and "接收器" in body)
            ):
                yield None
            continue
        if kind == "warranty":
            value = _warranty_claim(q, span[:match.start()], body)
        elif kind == "modes":
            value = _modes(body)
            if ("三模" in match[0] or re.search(r"插线|有线|三模", q)) and value != "bluetooth+2.4g-receiver+usb":
                continue
            if "双模" in match[0] and value != "bluetooth+2.4g-receiver":
                continue
        else:
            opened = re.fullmatch(r"(?:打开|掀开|揭开)" + _subject_pattern(q, model), span[:match.end()])
            value = _storage(body, opened_lid=bool(opened))
            if "槽" in q:
                if "槽" not in body:
                    continue
                if value == "bottom":
                    value = "bottom-slot"
        if value:
            yield value


def detail_values(question: str, text: str) -> set[str]:
    """Return comparable complete answers, never a partial or a bare denial."""
    return {v for v in _detail_claims(question, text) if v}


def detail_conflict(question: str, entries: list[str]) -> bool:
    values = {v for text in entries for v in _detail_claims(question, text)}
    return len(values) > 1


def detail_checks(question: str, text: str) -> list[dict]:
    """Display only validated attributes, never a stand-alone number from a neighbouring product."""
    kind = _detail_kind(question)
    if not kind:
        return []
    models = warranty.models(question)
    present = any(models & warranty.models(unit) and not _other_family(question, unit) and not _VARIANT.search(unit)
                  for unit in _BOUNDARY.split(text))
    values = detail_values(question, text)
    key = next(iter(values)) if len(values) == 1 else ""
    terms = {
        "direct-bt": "可通过蓝牙直连",
        "receiver-required": "不支持蓝牙直连，需使用 2.4 GHz 接收器",
        "bottom-slot": "鼠标底部的接收器收纳槽",
        "replace-dry": "更换干电池，机身不能插线充电",
        "charge-built-in": "内置锂电池，通过 USB 充电",
        "2.4g-receiver": "2.4 GHz 接收器", "bluetooth": "蓝牙",
        "bluetooth+2.4g-receiver": "蓝牙和 2.4 GHz 接收器",
        "bluetooth+2.4g-receiver+usb": "蓝牙、2.4 GHz 接收器和 USB 有线",
        "tail": "鼠标尾部", "bottom": "鼠标底部",
        "bottom-exposed": "底面外露收纳槽", "bottom-tail-exposed": "底面后部外露收纳槽",
        "under-magnetic-back-cover": "磁吸后盖下方", "bottom-power-switch": "底部电源开关旁",
        "battery-bay": "电池仓内", "under-cover": "上盖下方",
        "behind-wheel-under-magnetic-cover": "磁吸上盖下方，滚轮后方的接收器收纳槽",
    }
    label = {"cells": "电池数量和规格", "power": "机身供电方式", "modes": "连接方式", "direct_bt": "蓝牙直连", "storage": "接收器收纳位置",
             "warranty": "整机保修期"}[kind]
    value = terms.get(key, "")
    if key and kind == "cells":
        count, size = key.split("x")
        value = f"{count} 节 {size} 号电池"
    if key and kind == "warranty":
        duration, _, event = key.partition("@")
        start = {"signed": "自签收日起 ", "purchase": "自购买日起 "}.get(event, "")
        value = f"{start}{duration.removesuffix('mo')} 个月"
        if included := re.search(r"(\d{1,3})天(?:内)?换货", warranty.normal(question).replace(" ", "")):
            value += f"（含前 {included[1]} 天换货期）"
    return [
        dict(label="所问型号", value=MODEL_RE.search(question)[0].upper() if present else "未匹配同一型号", ok=present),
        dict(label=label, value=value or ("已核实" if key else "未找到唯一直接依据"), ok=bool(key)),
    ]


_OMITTED = r"(?:(?:本页|网页|页面|说明书)(?:上|中)?|此处)?(?:未|没有)(?:标[注明]|写明|列[出明]|说明|给出|注明)"
_RETURN_NOTICE = r"(?:(?:享受|支持|可享受)?(?:\d{1,2}|[一二两三四五六七八九十]{1,3})天无理由退货,)?"
_WARRANTY_PERIOD = rf"{_WHOLE}的?(?:保修|质保)(?:期限|期|时长|时间)"
_RECEIVER_IN_BOX = r"(?:(?:随盒|包装内|随机)?(?:附送|附带|配有|附有|内含)(?:一个|1个|个)?(?:迷你|微型)?(?:usb)?接收器,)?"


def _explicit_omission(question: str, text: str, kind: str) -> bool:
    """A narrow, complete statement of omission, not a denial of the service.

    Do not erase ambiguous mentions, other clauses, exceptions or separate
    sentences. A return window does not say how long warranty lasts; packing
    a receiver does not give its storage location.
    """
    if kind not in {"storage", "warranty"} or len(text) > 240:
        return False
    q = warranty.normal(question)
    span = warranty.normal(text).replace(" ", "").removesuffix("。")
    model = MODEL_RE.search(q)[0]
    if (len(MODEL_RE.findall(span)) != 1 or warranty.models(text) != {model}
            or _other_family(q, span) or _LIMITED.search(span) or _OTHER_DEVICE.search(span)):
        return False
    start = re.match(_subject_pattern(q, model) + ",?", span)
    if not start:
        return False
    body = span[start.end():]
    if kind == "warranty":
        consult = r"(?:请|可|需)?咨询(?:客服|售后)"
        return bool(re.fullmatch(rf"{_RETURN_NOTICE}(?:{_WARRANTY_PERIOD}{consult}|{_OMITTED}{_WARRANTY_PERIOD})", body))
    return bool("接收器" in body and re.fullmatch(rf"{_RECEIVER_IN_BOX}{_OMITTED}(?:接收器的?)?(?:收纳|存放)位置", body))


def detail_may_answer(question: str, text: str) -> bool:
    """Flag incomplete or ambiguous same-model claims for review, never as proof."""
    kind = _detail_kind(question)
    if not kind:
        return False
    models = warranty.models(question)
    if len(models) != 1:
        return False
    if _explicit_omission(question, text, kind):
        return False
    if kind == "power":
        return bool(models & warranty.models(text) and _POWER_CUE.search(warranty.normal(text).replace(" ", "")))
    if (kind == "cells" and models == warranty.models(text)
            and re.search(rf"(?:{_COUNT}\s*[节颗]|{_SIZE})\s*(?:碱性|干)?电池", text, re.I)):
        return True
    for unit in _BOUNDARY.split(text):
        span = warranty.normal(unit)
        if not models & warranty.models(span):
            continue
        if kind == "cells" and re.search(r"电池(?!仓|舱)|几节|\d节|[五七57]号", span):
            if re.search(r"(?:清单|包装|随盒|随机).{0,6}(?:不含|未附|不附带)(?:干)?电池", span) and not re.search(
                    rf"{_SIZE}|节|规格|数量|无需|不用|不使用|充电", span, re.I):
                continue
            return True
        if kind == "warranty" and warranty.TERM.search(span):
            if re.search(_WHOLE, span) or not re.search(r"接收器|电池|滚轮|按键|配件|充电线|鼠标垫", span):
                return True
        if kind in {"modes", "direct_bt"}:
            if re.search(r"连接|配对|双模|单模|三模", span):
                return True
            if re.search(r"蓝牙|bluetooth|2\.4\s*g", span) and not re.search(r"收纳|存放|质保|保修", span):
                return True
        if kind == "storage" and "接收器" in span and re.search(
                r"收纳|位置|存放|存储|保管|放|装在|收在|藏|取出|找到|仓|舱|槽|底部|尾部|上盖|"
                r"接收器(?:不?在|位于)|(?:没有|无|不含|不带|不配备)接收器", span):
            return True
    return False


def catalog_conflict(question: str, entries: list[str]) -> bool:
    """Do not hide a conflict behind a higher-ranked item or a different product name."""
    if warranty.TERM.search(question):
        lengths = {}
        for text in entries:
            if warranty.eligible(text, question) and (policy := warranty.parse_policy(text)):
                lengths.setdefault(policy.scope, set()).add(policy.months)
        if any(len(values) > 1 for values in lengths.values()):
            return True
    for model in set(MODEL_RE.findall(question)):
        products, denied = set(), set()
        for text in entries:
            products.update(product_claims(text, model))
            for span in _BOUNDARY.split(text):
                if [m.casefold() for m in MODEL_RE.findall(span)] == [model.casefold()]:
                    denied.update(re.findall(rf"{re.escape(model)}\s*(?:不是|并非|不属于)\s*({PRODUCT_NAME_RE.pattern})",
                                             span, re.I))
        if any(p.endswith("鼠标") and p != "鼠标" for p in products):
            products.discard("鼠标")
        if len(products) > 1 or any(p.endswith(negated) for negated in denied for p in products):
            return True
    seen = {}
    for text in entries:
        for key, values in measurement(question, text).items():
            seen.setdefault(key, set()).update(values)
    return any(len(v) > 1 for v in seen.values())


def _bound(span, question, models):
    if (_UNCERTAIN.search(span) or _ACCESSORY.search(span) or _VARIANT.search(span)
            or (_detail_kind(question) and _other_family(question, span))):
        return False
    names = PRODUCT_NAME_RE.findall(span)
    requested = [p for p in PRODUCT_NAME_RE.findall(question) if p.endswith("鼠标")] or ["鼠标"]
    if not names and _detail_kind(question) == "cells" and _named_subject(
            question, warranty.normal(span).replace(" ", ""), "cells"):
        return True
    if not names or any(not p.endswith("鼠标") for p in names):
        return False
    if not all(any(p.endswith(q) for p in names) for q in requested):
        return False
    if (len(models) == 1 and _detail_kind(question) == "cells" and len(MODEL_RE.findall(span)) == 1
            and warranty.models(span) == warranty.models(question)):
        # Whitespace around an SKU is optional for a compact product title.
        # Only trust an exact, complete subject followed by a power predicate.
        compact = warranty.normal(span).replace(" ", "")
        if re.match(_subject_pattern(question, models[0].casefold()) + _SUBJECT_PREDICATE["cells"], compact):
            return True
    return not models or (len(models) == 1 and any(
        name.endswith(requested[0]) for name in product_claims(span, models[0])))


def _compact_cells(span: str) -> str:
    """Accept an alias such as AA（五号） only when both notations agree."""
    compact = warranty.normal(span).replace(" ", "")
    compact = _INLINE_ALIAS.sub(r"\1(\2)", compact)
    for match in _ALIAS.finditer(compact):
        if _SIZE_LOOKUP[match[1].upper()] != _SIZE_LOOKUP[match[2].upper()]:
            return ""
    return _ALIAS.sub(r"\1", compact)


def _sized(question: str) -> bool:
    return bool(_SIZE_CUE.search(question) or _ASK_CELL_FORMAT.search(question) or _ALIAS.search(
        warranty.normal(question).replace(" ", "")))


def _cell_claims(question: str, text: str):
    q = _compact_cells(question)
    remainder = re.sub("几节|几号", "", _ASK_CELL_FORMAT.sub("", q))
    # A completed purchase can introduce a question about fitting cells.
    # Do not strip an order condition or a request to order accessories.
    remainder = re.sub(r"下单了(?=[\u4e00-\u9fff]{0,12}[a-z]+-?\d)", "", remainder)
    if (not q or _OTHER_ASK.search(remainder) or re.search(
            r"整机|保修|质保|连接|接收器|蓝牙|锂电|容量|电压|电池仓|电池舱|碱性|可充|电池寿命|包装|随盒|赠送|附带|附送|标配", q)):
        return
    requested = {_SIZE_LOOKUP[size.upper()] for size in re.findall(rf"({_SIZE})(?:碱性|干)?电池", q, re.I)}
    model = MODEL_RE.search(question)[0]
    for span in _BOUNDARY.split(_introduced_statements(text, "cells")):
        if warranty.models(span) != warranty.models(question) or _LIMITED.search(span):
            continue
        if (_bound(span, question, [model])
                and re.search(r"(?:无需|不(?:需|用|装|能|可|使用)|禁止|请勿|不得).{0,8}电池", span)):
            # A denial cannot establish a replacement specification, but
            # must not disappear behind a positive claim in the other layer.
            yield None
            continue
        if len(re.findall(rf"{_COUNT}\s*[节颗]", span)) != 1:
            continue
        fields = measurement(question, span)
        count, sizes = fields["cells"], fields["cell_size"]
        if len(count) == len(sizes) == 1 and (not requested or sizes == requested):
            yield f"{next(iter(count))}x{next(iter(sizes))}"


def measurement(question: str, text: str) -> dict[str, set[str]]:
    """Only use explicit values for the requested SKU. Multiple values need review."""
    models = MODEL_RE.findall(question)
    fields = {}
    sized = _sized(question)
    if sized:
        fields["cell_size"] = set()
    for key, cue, pattern in (("dpi", "DPI|分辨率", _DPI), ("cells", "几节|电池数量|多少节", _CELLS)):
        if not re.search(cue, question, re.I) and not (key == "cells" and sized):
            continue
        values = fields[key] = set()
        for span in _BOUNDARY.split(text):
            if key == "cells":
                # A trailing inventory disclaimer only concerns what ships
                # in the box. Keep all conditions on operating the device.
                span = re.sub(r"[，,]\s*(?:包装(?:内|中)?|随盒)(?:不含|未附|不附带)(?:干)?电池\s*$", "", span)
                if _OTHER_DEVICE.search(span):
                    continue
            if len(models) != 1 or not _bound(span, question, models):
                continue
            if re.search(r"不需要|无需|不使用|不能|并不|不含|不配|不等于|不超过|最多|最高|可选|另购|备用|赠送|可调|[~～]|\d\s*[-至到/]\s*\d", span):
                continue
            if key == "cells":
                if _NOT_POWER.search(span) or _DOUBTFUL.search(span) or re.search("或|另售|至少|最多|可选", span):
                    continue
                span = _compact_cells(span)
                # A size declaration and a per-mouse count may form a single
                # expression in that order. Never join independent sentences.
                if reverse := _SIZE_FIRST.search(span):
                    if sized:
                        fields["cell_size"].add(_SIZE_LOOKUP[reverse[1].upper()])
                    values.add(reverse[2].translate(str.maketrans("一二两三四五六七八九", "1223456789")))
                    continue
            for match in pattern.finditer(span):
                if key == "cells" and sized:
                    # Count and format must be bound in one expression, never
                    # assembled from an accessory, another SKU or another sentence.
                    if not match[2]:
                        continue
                    fields["cell_size"].add(_SIZE_LOOKUP[re.sub(r"\s", "", match[2]).upper()])
                value = next(v for v in match.groups() if v)
                values.add(value.translate(str.maketrans("一二两三四五六七八九", "1223456789")))
    return fields


def mouse_scope(question: str, text: str, kind: str, price, feedback) -> str:
    """Return only passages whose item and requested fact can be checked together."""
    models = MODEL_RE.findall(question)
    if _ACCESSORY.search(question):
        return ""
    if kind in {"price", "reputation"}:
        if re.search(r"DPI|分辨率|电池|几节|接收器|续航|配对|质保|保修|重量|连接", question, re.I):
            return ""
        pattern = price if kind == "price" else feedback
        return "。".join(s for s in re.split(r"[，,。；;\n]", text)
                        if _bound(s, question, models) and pattern.search(s))
    spans = [s for s in _BOUNDARY.split(text) if _bound(s, question, models)]
    if kind == "products":
        if _MODE_ASK.search(question) or re.search(r"连(?:上)?(?:电脑|笔记本|台式机)", question):
            return ""
        if re.search(r"蓝牙|接收器|连接|重量|多重|续航|保修|质保|兼容|配对|颜色|充电|几克|尺寸|按键|回报率|值得|适合|握感|舒适|静音|试用", question):
            return ""
        fields = measurement(question, text)
        if fields and not all(len(v) == 1 for v in fields.values()):
            return ""
        if "cell_size" in fields:
            sizes = {_SIZE_LOOKUP[re.sub(r"\s", "", v).upper()]
                     for v in re.findall(rf"({_SIZE})\s*(?:碱性|干)?电池", question, re.I)}
            if sizes and sizes != fields["cell_size"]:
                return ""
        if "电池" in question and "cells" not in fields:
            return ""
        if not models and re.search("哪些|哪几|型号|系列|清单", question):
            spans = [s for s in spans if MODEL_RE.search(s)]
    return "。".join(spans)
