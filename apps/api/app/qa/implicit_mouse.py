"""Quote a named mouse fact for an unqualified question, never infer a selected SKU."""
import re

from app.qa.scope_support import (
    Reply, _CONFLICT, _PRODUCT_TOPICS, _QUALIFIER, _codes, _compact, _neutral_context,
    _number, _quote, _reliable, _uncertain,
)
from app.retrieval.evidence_builder import EvidenceHit

_MOUSE = r"(?:这款|这个|这只)?(?:无线鼠标|鼠标)?"
_ASK = {
    "weight": _MOUSE + r"(?:装(?:上|入)?(?:原配)?电池后|把(?:送的|随附的|原装的)?(?:那节)?电池装(?:进去|上),?)"
              r"(?:鼠标)?(?:拿在手里)?(?:大概|约)?(?:有?多重|有?多少克|重几克)",
    "receiver": r"(?:我?(?:拆了盒子|开箱后|拆开包装)(?:没找到|没看见)(?:插电脑的)?(?:那个)?小?)?"
                + _MOUSE + r"的?(?:usb)?接收器,?(?:出厂时)?(?:放|收|藏)?在?哪(?:里|儿)?了?",
    "warranty": _MOUSE + r"(?:能)?(?:保修|质保|保)(?:多久|几年|几个月|多长时间)(?:啊|呢)?[,?]"
                r"(?:是)?从(?:哪天|什么时候|我买的那天|购买当天|签收当天)(?:开始|起)?算吗?",
    "middle": r"(?:我经常按)?" + _MOUSE + r"(?:滚轮中键|中键|滚轮)(?:关网页,这个键)?"
              r"(?:按下去|按下|按压|点击)(?:会有咔哒声|有声音|有声|静音|会响)吗?",
}
_CUES = {
    "weight": re.compile(r"称重|重量|净重|重约|[0-9](?:克|g)"),
    "receiver": re.compile(r"接收器|接收头"),
    "warranty": re.compile(r"保修|质保|包修|延保|保外|不保|拒保|免保"),
    "middle": re.compile(r"中键|滚轮(?:按|点击|静音|有声)"),
}
_FACT = {
    "weight": re.compile(r"装(?:入|上)(?:一节)?(?:随盒附送|随附|原配|原装)的?(?:五号|七号)?电池后"
                         r"(?:称重|净重|重量|重)(?:约为|约|为)?[1-9]\d{0,2}(?:\.\d{1,2})?(?:克|g)"),
    "receiver": re.compile(r"的?(?:usb)?接收器(?:出厂时)?(?:收|放|藏|收纳)在"
                           r"(?:电池盖|底盖|鼠标底部)(?:内侧)?的?卡槽(?:内|里)?"),
    "warranty": re.compile(r"(?:自|从)(?:购买|签收|开票|收货)(?:之日|当天|日)起"
                           r"(?:(?:享受|享有)(?P<first>[1-9]\d?|[一二两三四五六七八九十]{1,3})"
                           r"(?:年|个月)(?:保修|质保)|(?:保修|质保)(?P<last>[1-9]\d?|[一二两三四五六七八九十]{1,3})"
                           r"(?:年|个月))"),
    "middle": re.compile(r"的?(?:左右主键均采用(?:静音|有声)微动,)?(?:滚轮中键|中键)"
                         r"(?:为|采用|是)(?:普通)?(?:有声|静音)(?:按键|微动)"),
}
_SUBJECT = re.compile(r"(?P<model>[a-z0-9一-鿿_-]{2,20}?)(?:无线)?鼠标")
_AMBIGUOUS = re.compile(
    r"所有|全系|全店|全部|通用|不同|这款|该款|这只|本店|那款|同款|多款|本款|其他|和|与|以及|"
    r"无线|蓝牙|游戏|办公|鼠标|适用|针对|若|购买|赠送|特价|促销|活动|渠道|期间|样品|预售|批次|短按|长按"
)
_TOPICS = _PRODUCT_TOPICS | {"重量", "保修", "质保", "按键", "包装", "售后", "配件"}


def _topic(question: str) -> str:
    q = re.sub(r"^(?:请问|想问一下),?", "", _compact(question))
    q = re.sub(r"[呀呢啊]$", "", q)
    return next((k for k, pattern in _ASK.items() if re.fullmatch(pattern, q)), "")


def request(question: str) -> bool:
    return bool(_topic(question))


def related(text: str, question: str) -> bool:
    # Another mouse is relevant even if its description omits this property.
    topic = _topic(question)
    body = _compact(text)
    return bool(topic and ("鼠标" in body or _codes(text) or _CUES[topic].search(body)))


def reply(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("请提供所问鼠标的完整型号和版本。现有资料无法唯一核对该型号及适用条件。")
    topic = _topic(question)
    if not topic or len({h.merchant_id for h in hits}) != 1:
        return unknown
    models = set()
    facts = {}
    for hit in hits:
        if not related(hit.content, question):
            continue
        body = _compact(hit.content)
        # In a usage instruction the action can precede the product name.
        identity = _SUBJECT.match(re.sub(r"^(?:短按|长按)", "", body))
        if not identity or body.count("鼠标") != 1:
            return unknown
        model = identity["model"]
        if (_QUALIFIER.search(model) or _AMBIGUOUS.search(model)
                or not re.search(r"[a-z一-鿿]", model)
                or re.search(r"[a-z0-9_-]\s+[a-z0-9_-]", hit.content, re.I)
                or len(_codes(model)) > 1 or set(_codes(body)) != set(_codes(model))
                or not hit.merchant_id or hit.merchant_name != name
                or hit.kind not in {"faq", "products"} or not _reliable(hit)
                or not _neutral_context(hit, _TOPICS, model)
                or hit.content.strip() != (hit.evidence or "").strip()
                or (hit.snippet or hit.content).strip() != hit.content.strip()):
            return unknown
        models.add(model)
        if len(models) > 1:
            return unknown
        if not _CUES[topic].search(body):
            continue
        subject = _SUBJECT.match(body)
        if not subject or subject["model"] != model or re.search(r"\d\s+\d", hit.content):
            return unknown
        fact = _FACT[topic].fullmatch(body[subject.end():])
        if not fact or (topic == "warranty" and _number(fact["first"] or fact["last"]) <= 0):
            return unknown
        facts.setdefault(fact[0], hit)
    if not facts:
        return unknown
    if len(facts) > 1:
        return "同款鼠标的资料不一致，需核对版本和适用条件。", [], _CONFLICT
    hit = next(iter(facts.values()))
    return _quote(hit, f"仅适用于原文中的{models.pop()}鼠标。若你问的是其他型号，请补充型号后再核对。")
