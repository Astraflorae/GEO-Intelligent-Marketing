"""Quote packaging details only when the product and measuring conditions agree."""
import re

from app.qa.scope_support import (
    Reply, _CONFLICT, _PRODUCT_TOPICS, _compact, _neutral_context, _quote,
    _reliable, _uncertain, _without_name,
)
from app.retrieval.evidence_builder import EvidenceHit

# Match an explicit subject, not an arbitrary substring in a product family.
_ITEM = r"(?P<item>[\u4e00-\u9fffa-z0-9_-]{2,20}?)"
_UNCLEAR = re.compile(r"这款|那款|这只|这个|那个|哪个|和|还是|或者|不是|除了|其他|据说|如果|能否|不同|对比|是否|未|不含|另购")
_BATTERY = r"(?:随盒送的|随附的?|原配的?|原装的?|附带的?)(?:那节|一节)?电池"
_END = r"(?:啊|呀|呢|吗)?"
_ASK = {
    "weight": (
        _ITEM + r"(?:无线鼠标|鼠标)?(?:装上|装入|放进|放入|带上|含)" + _BATTERY +
        r"(?:后|以后)?[,]?(?:拿在手里)?(?:大概|约)?(?:有?多重|有?多少克|重量是多少|重几克)" + _END,
    ),
    "receiver": (
        _ITEM + r"(?:的)?(?:usb)?接收器(?:出厂时|出厂|开箱时)?(?:放在|在|藏在|收纳在)(?:哪里|哪儿|什么位置)" + _END,
        r"(?:刚拆开|刚打开|刚拆封)" + _ITEM +
        r",?(?:盒子里|包装里)?(?:没瞧见|没看到|没找到)(?:插电脑的那个小东西|(?:usb)?接收器),?(?:藏|放)(?:在)?(?:哪里|哪儿)了?" + _END,
    ),
    "cable": (
        r"(?:我买)?" + _ITEM + r"(?:的话)?[,]?(?:的|盒子里|包装里)?(?:附赠|送|附带|随附)(?:的)?(?:那根)?"
        r"(?:充电线|线)(?:从头到尾)?(?:有?多长|有?多少厘米|长度是多少)" + _END,
    ),
}
_FACT = {
    "weight": r"(?:无线鼠标|鼠标)?净重(?:约|为)?\d{1,3}(?:\.\d{1,2})?(?:克|g),"
              r"(?:称重时)?已(?:装入|装上)" + _BATTERY + r",(?:未计入|不含|不包括)(?:usb)?接收器",
    "receiver": r"(?:无线鼠标|鼠标)?出厂时已将(?:usb)?接收器放在(?:电池盖|底盖)内侧的?卡槽里?(?:,打开底盖就能取出)?",
    "cable": r"的?(?:包装内附|包装内随附|附赠|随附)一根\d{1,3}(?:\.\d{1,2})?(?:厘米|米|cm|m)长的"
             r"(?:usb-[ac]转usb-[ac])?充电线",
}
_CUES = {
    "weight": re.compile(r"净重|重量|称重|\d(?:克|g)"),
    "receiver": re.compile(r"接收器|接收头"),
    "cable": re.compile(r"(?:数据线|充电线|线长|配线)"),
}


def _query(question):
    q = re.sub(r"^(?:请问|我想知道|想知道|想问一下),?", "", _compact(question))
    if ("电池" in q and re.search(r"充电线|带线|送线", q) and re.search(r"买|备|另购", q)):
        return "power", ""
    if len(q) > 96:
        return None
    for topic, patterns in _ASK.items():
        for pattern in patterns:
            match = re.fullmatch(pattern, q)
            if match:
                return topic, match["item"]
    return None


def request(question: str) -> bool:
    return _query(question) is not None


def related(text: str, question: str) -> bool:
    query = _query(question)
    if not query:
        return False
    body = _compact(text)
    topic, _ = query
    if topic == "power":
        return bool(re.search(r"电池|充电线|数据线|带线|包装清单|另购", body))
    if topic == "cable" and re.search(r"保修|质保", body) and not re.search(r"长|厘米|米|cm", body):
        return False
    if topic == "receiver" and re.fullmatch(_ITEM + _FACT["weight"], body):
        return False
    return bool(_CUES[topic].search(body))


def reply(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("资料不足以核对这款产品的包装、配件或称重条件，请确认完整型号和版本。")
    query = _query(question)
    if not query:
        return unknown
    topic, item = query
    if topic == "power":
        return _power(question, name, hits)
    if _UNCLEAR.search(item) or any(hit.merchant_name != name for hit in hits):
        return unknown
    found = {}
    for hit in hits:
        if not related(hit.content, question):
            continue
        body = _without_name(hit.content, name)
        if (not _reliable(hit) or hit.kind not in {"products", "faq", "introduction"}
                or not _neutral_context(hit, _PRODUCT_TOPICS | {"包装", "配件", "包装清单", "重量"}, item)
                or hit.content.strip() != (hit.evidence or "").strip()
                or not re.fullmatch(re.escape(item) + _FACT[topic], body)):
            return unknown
        found.setdefault(body, hit)
    if len(found) > 1:
        return "包装或规格资料不一致，请先核对版本和来源。", [], _CONFLICT
    if not found:
        return unknown
    notes = {
        "weight": "这个重量包含原配电池，未计入接收器。",
        "receiver": "若你找的是接收器，请按原文核对出厂收纳位置。",
        "cable": "长度仅适用于原文所述版本随附的充电线。",
    }
    return _quote(next(iter(found.values())), notes[topic])


_POWER_ASK = re.compile(
    r"(?:我下单)?(?:还得|需要|要|需不需要|还要)?(?:另外|另)?(?:买|备|购)电池吗[,?]"
    r"(?:要是充电用的,)?(?:盒子里|包装里)?(?:带|送|附带)(?:充电)?线(?:不|吗)?"
)
_SUBJECT = r"(?P<model>[\u4e00-\u9fffa-z0-9_-]{2,20}(?:无线)?鼠标)"
_BUILTIN = re.compile(_SUBJECT + r"内置(?:可)?充电电池(?:,拔掉充电线后整机重约\d{1,3}克)?")
_INCLUDED = re.compile(_SUBJECT + r"包装(?:里|内)(?:附有|含有|附带)一根(?:type-c|usb-c)?充电线(?:,不含充电头)?")


def _power(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("请核对具体型号的电池配置和包装清单。仅凭充电接口无法判断是否随附充电线。")
    if not _POWER_ASK.fullmatch(_without_name(question, name)):
        return unknown
    parts = {}
    models = set()
    for hit in hits:
        if not related(hit.content, question):
            continue
        body = _without_name(hit.content, name)
        match = _BUILTIN.fullmatch(body) or _INCLUDED.fullmatch(body)
        if (not match or _UNCLEAR.search(match["model"]) or re.search(r"仅限|旧款|非|假设|可能|据说|未|不|除", match["model"]) or not _reliable(hit)
                or hit.kind not in {"products", "faq"} or hit.content.strip() != (hit.evidence or "").strip()
                or not _neutral_context(hit, _PRODUCT_TOPICS | {"包装", "包装清单"}, match["model"])):
            return unknown
        models.add(match["model"])
        parts.setdefault(match.re, hit)
    if len(models) != 1 or len(parts) != 2:
        return unknown
    ordered = parts[_BUILTIN], parts[_INCLUDED]
    answer = f"如果你问的是{models.pop()}，机身内置充电电池，无需另购电池。包装内附有充电线。"
    return (answer + "\n" + "\n".join(f"资料原文：“{h.content.strip()}”" for h in ordered),
            [h.item_id for h in ordered], "")
