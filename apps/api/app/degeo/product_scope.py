"""Scope narrow hardware claims to one product, one catalog entry and one attribute."""
from __future__ import annotations

import re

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
    rf"\s*({_COUNT})\s*节\s*({_SIZE})?\s*(?:碱性|干)?电池", re.I)
_SIZE_FIRST = re.compile(
    rf"(?:(?:采用|使用|由|需要|需用)(?={_SIZE}(?:碱性|干)?电池)|电池(?:大小|规格|尺寸|型号)(?:为|是|:))"
    rf"({_SIZE})(?:(?:碱性|干)?电池(?:供电)?)?,"
    rf"(?:每只|每台|每个|每次|单只|每一只)(?:鼠标)?(?:须|需|要)?(?:装入?|安装|使用|用|需|需要)"
    rf"({_COUNT})节(?:电池)?$",
    re.I,
)
_NOT_POWER = re.compile(r"附送|随赠|包装|备用|附带|赠品|内含|礼品|套装|键盘|遥控|适用|建议|无需|并非|不应|切勿|请勿|不要|禁止|不得|不可|不能|不需|不用|不装|不适|非标|收纳|充电器|电池盒|接收器")
_SIZE_CUE = re.compile(rf"几号|多少号|{_SIZE}\s*(?:碱性|干)?电池", re.I)
_ASK_CELL_FORMAT = re.compile(
    r"电池(?:时|应该)?[,，]?(?:该|应|需|要|得|挑|选|买|用|选择|挑选){0,4}"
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
# Keep the SKU and the complete answer together in *one* sentence.  In
# particular we must not assemble a dual-mode claim from two partial hits.
_LOCATION_ASK = re.compile(r"收纳|收在|放在|放哪|藏在|藏哪|存放|放回|收好|收哪|在哪|哪里|哪儿|什么位置|什么地方|何处")
_MODE_ASK = re.compile(
    r"连法|连(?:接)?(?:上)?(?:电脑|笔记本|台式机)?的?(?:方式|模式|方法|类型|途径|办法)|"
    r"(?:几种|哪些|什么|如何|怎么).{0,6}(?:连接|连电脑|连上)|双模|蓝牙.{0,12}接收器")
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
_DENIED = re.compile(r"不(?:再|能|可|支持|提供|含|在|是|享|带|设|保|收纳|存放)|并非|未(?:提供|配备|支持|设)|没有|无(?:法|保修|质保|接收器|蓝牙)|已停|取消|失效|作废")


def _detail_kind(question: str) -> str:
    q = warranty.normal(question)
    if "鼠标" not in q or len(MODEL_RE.findall(q)) != 1:
        return ""
    if "接收器" in q and _LOCATION_ASK.search(q):
        return "storage"
    if _ACCESSORY.search(q):
        return ""
    if warranty.TERM.search(q) and _TERM_ASK.search(q):
        return "warranty"
    if _MODE_ASK.search(q):
        return "modes"
    if "电池" in q and _sized(q):
        return "cells"
    return ""


def detail_request(question: str) -> bool:
    """Route also ambiguous requests to the stricter evidence check."""
    return bool(_detail_kind(question))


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


def _modes(body: str) -> str:
    # Receiver first is common in instructions. Move the frequency only
    # when an explicit link to the wireless connection immediately follows.
    body = re.sub(r"(?:usb)?接收器(?:进行|走|实现|建立)(2\.4g(?:hz)?)无线连接", r"\1接收器连接", body)
    body = re.sub(r"(?<![\d.])(2\.4g(?:hz)?)的?(?:usb)?(?:无线)?接收器", r"\1接收器", body)
    body = re.sub(r"^(,?)(?:只有|仅有)一种连接方式,(?:需|须|需要)(?:插入|使用)", r"\1仅支持使用", body)
    body = re.sub(r"直接与(?:电脑|笔记本)(?=蓝牙配对)", "", body)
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


def _storage(body: str) -> str:
    if body.count("接收器") != 1 or re.search(r"包装|备用|附近|丢失|保护套|转接|充电|或|也可", body):
        return ""
    if re.search(_EXPOSED, body):
        # An exposed slot on the mouse itself is different from an
        # external battery-bay edge or a covered internal compartment.
        if re.search(r"电池|舱|电脑|盒子|拓展|扩展|底座|外壳|皮套|键盘|掌托", body):
            return ""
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
_SERVICE = r"(?:保修|质保)(?:期限|时长|时间|期|服务)?"
_POLICY = rf"{_WHOLE}的?{_SERVICE}"
_OFFERS = r"(?:享受|享有|提供|有|可享|可享受)"
_DURATION = re.compile(r"([1-9]\d{0,2}|[一二两三四五六七八九十]{1,3})(年半|年|个月)|半年")
_PURCHASE_START = re.compile(r"(?:自|从)?(?:购买|购入|购机)(?:之日|当日|当天|日)(?:算起|起算|起|开始计算)")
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


def _detail_claims(question: str, text: str):
    kind = _detail_kind(question)
    q = warranty.normal(question)
    if not kind or _LIMITED.search(q):
        return
    if kind == "cells":
        yield from _cell_claims(q, text)
        return
    ask = _PURCHASE_START.sub("", q) if kind == "warranty" else q
    if _OTHER_ASK.search(ask):
        return
    if kind in {"modes", "storage"} and re.search(r"电池(?!仓|舱)|哪里买|在哪买|保修|质保", q):
        return
    if kind == "warranty" and (re.search(r"接收器|电池|蓝牙|连接|零件|部件|包修|外壳", q)
                               or _OTHER_START.search(q) or len(_PURCHASE_START.findall(q)) > 1):
        return
    if kind == "storage" and _MODE_ASK.search(q):
        return
    model = MODEL_RE.search(q)[0]
    sku = re.escape(model)
    name = re.search(r"(?:无线|有线|蓝牙)?鼠标" if kind == "storage" else MOUSE, q)
    if not name or warranty.models(q) != {model}:
        return
    mouse = r"(?:无线|有线|蓝牙)?鼠标" if name[0] == "鼠标" else name[0]
    binding = re.compile(rf"(?:{sku}(?:是|为|型|款|这款|型号的)?{mouse}|{mouse}(?:型号为?)?{sku})")
    for unit in re.findall(r"[^。；;！!？?\n]+[？?]?", text):
        sentence = warranty.normal(unit)
        if (len(sentence) > 240 or "?" in sentence or warranty.models(sentence) != {model}
                or len(MODEL_RE.findall(sentence)) != 1 or _LIMITED.search(sentence)):
            continue
        span = sentence.replace(" ", "")
        match = binding.search(span)
        if not match and kind == "modes" and name[0] == "无线鼠标" and "无线连接" in span:
            # A manual may call it simply a mouse when describing both
            # wireless modes. Never infer a radio from the model alone.
            match = re.search(rf"{sku}鼠标(?!垫|包|接收器|脚贴|充电器|配件)", span)
            if match and "无线连接" not in span[match.end():]:
                continue
        if not match:
            continue
        body = span[match.end():]
        if _DOUBTFUL.search(span):
            if _DENIED.search(body) and (
                (kind == "modes" and (_BT.search(body) or "接收器" in body)) or
                (kind == "warranty" and re.search(_WHOLE, body) and warranty.TERM.search(body)) or
                (kind == "storage" and "接收器" in body)
            ):
                yield None
            continue
        if kind == "warranty":
            value = _purchase_term(span[:match.start()], body, ask != q)
        else:
            value = {"modes": _modes, "storage": _storage}[kind](body)
        if value:
            yield value


def detail_values(question: str, text: str) -> set[str]:
    """Return comparable complete answers, never a partial or a denial."""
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
    present = bool(models & warranty.models(text))
    values = detail_values(question, text)
    key = next(iter(values)) if len(values) == 1 else ""
    terms = {
        "2.4g-receiver": "2.4 GHz 接收器", "bluetooth": "蓝牙",
        "bluetooth+2.4g-receiver": "蓝牙和 2.4 GHz 接收器",
        "bottom-exposed": "底面外露收纳槽", "bottom-tail-exposed": "底面后部外露收纳槽",
        "under-magnetic-back-cover": "磁吸后盖下方", "bottom-power-switch": "底部电源开关旁",
        "battery-bay": "电池仓内", "under-cover": "上盖下方",
    }
    label = {"cells": "电池数量和规格", "modes": "连接方式", "storage": "接收器收纳位置",
             "warranty": "整机保修期"}[kind]
    value = terms.get(key, "")
    if key and kind == "cells":
        count, size = key.split("x")
        value = f"{count} 节 {size} 号电池"
    if key and kind == "warranty":
        value = f"{key.removesuffix('mo')} 个月"
    return [
        dict(label="所问型号", value=MODEL_RE.search(question)[0].upper() if present else "未匹配同一型号", ok=present),
        dict(label=label, value=value or ("已核实" if key else "未找到唯一直接依据"), ok=bool(key)),
    ]


def detail_may_answer(question: str, text: str) -> bool:
    """Flag incomplete or ambiguous same-model claims for review, never as proof."""
    kind = _detail_kind(question)
    if not kind:
        return False
    models = warranty.models(question)
    if len(models) != 1:
        return False
    for unit in _BOUNDARY.split(text):
        span = warranty.normal(unit)
        if not models & warranty.models(span):
            continue
        if kind == "cells" and re.search(r"电池(?!仓|舱)|几节|\d节|[五七57]号", span):
            return True
        if kind == "warranty" and warranty.TERM.search(span):
            if re.search(_WHOLE, span) or not re.search(r"接收器|电池|滚轮|按键|配件|充电线|鼠标垫", span):
                return True
        if kind == "modes":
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
    if _UNCERTAIN.search(span) or _ACCESSORY.search(span):
        return False
    names = PRODUCT_NAME_RE.findall(span)
    requested = [p for p in PRODUCT_NAME_RE.findall(question) if p.endswith("鼠标")] or ["鼠标"]
    if not names or any(not p.endswith("鼠标") for p in names):
        return False
    if not all(any(p.endswith(q) for p in names) for q in requested):
        return False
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
            r"整机|保修|质保|连接|接收器|蓝牙|锂电|容量|电压|电池仓|电池舱|碱性|可充|电池寿命", q)):
        return
    requested = {_SIZE_LOOKUP[size.upper()] for size in re.findall(rf"({_SIZE})(?:碱性|干)?电池", q, re.I)}
    model = MODEL_RE.search(question)[0]
    for span in _BOUNDARY.split(text):
        if warranty.models(span) != warranty.models(question) or _LIMITED.search(span):
            continue
        if (_bound(span, question, [model])
                and re.search(r"(?:无需|不(?:需|用|装|能|可|使用)|禁止|请勿|不得).{0,8}电池", span)):
            # A denial cannot establish a replacement specification, but
            # must not disappear behind a positive claim in the other layer.
            yield None
            continue
        if len(re.findall(rf"{_COUNT}\s*节", span)) != 1:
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
