"""Resolve Bluetooth pairing capacity and switching instructions together."""
import re

from app.qa.device_capabilities import _COUNT, _limit
from app.qa.scope_support import (
    Reply, _CONFLICT, _CONDITIONAL, _PRODUCT_TOPICS, _QUALIFIER, _codes, _compact,
    _neutral_context, _number, _reliable, _uncertain, _without_name,
)
from app.retrieval.evidence_builder import EvidenceHit

_TOPICS = _PRODUCT_TOPICS | {"蓝牙", "蓝牙配对", "配对记录", "设备切换", "蓝牙切换", "按键说明"}
_MEMORY = re.compile(r"记住|记忆|保留|保存|存储|槽位|配对|配好对")
_SWITCH = re.compile(r"切换|换到|换成|换设备|按哪")
_ASK = re.compile(
    r"(?:我(?:手头|手上|有)(?:有)?(?:好几|多|几)台(?:电脑|设备),)?"
    r"(?P<model>[a-z0-9\u4e00-\u9fff_-]{1,24}?)的?"
    r"(?:用蓝牙|蓝牙模式下?)?(?:最多)?(?:能|可以|可)?(?:最多)?"
    r"(?:(?:记住|记忆|保留|保存|存储)(?:几|多少)台(?:蓝牙设备|设备的蓝牙配对记录|设备)"
    r"|(?:跟|和)(?:几|多少)台(?:电脑|设备)?配好对留着)"
    r"[,、?]?(?:在(?:已配对的)?设备之间)?"
    r"(?:(?:怎么|如何|怎样)切换(?:设备|到另一台)?|(?:想)?换到另一台(?:用)?(?:得|要)?按(?:哪儿|哪里|哪个键))"
    r"(?:呀|啊|呢)?"
)
_SLOTS = re.compile(
    rf"蓝牙(?:模式)?(?:设有|有|提供)(?P<count>{_COUNT})个独立的?配对槽位,"
    r"每个槽位(?:可以|可|能)记住(?:一|1)台设备"
)
_ACTION = r"(?P<press>短按|长按)(?:一次|1次)?"
_BUTTON = r"(?P<key>(?:底部|侧面|背面)的?(?:圆键|切换键|蓝牙键|配对键))"
_CAUTION = r"(?:,(?P<other>长按|短按)会进入重新配对模式)?"


def request(question: str) -> bool:
    q = _compact(question).replace("bluetooth", "蓝牙")
    return bool("蓝牙" in q and _MEMORY.search(q) and _SWITCH.search(q))


def _subject(q: str) -> str:
    match = _ASK.fullmatch(q.replace("bluetooth", "蓝牙"))
    if not match or _CONDITIONAL.search(q):
        return ""
    model = match["model"]
    if _QUALIFIER.search(model) or re.search(r"同时|和|以及|对比|还是|蓝牙|配对|连接", model):
        return ""
    return model


def related(text: str, question: str, name: str = "") -> bool:
    body = _compact(text)
    if not request(question) or not (_MEMORY.search(body) or _SWITCH.search(body)):
        return False
    model = _subject(_without_name(question, name))
    if not model:
        return True  # Ambiguous request: let reply abstain.
    if codes := _codes(model):
        return codes[0] in _codes(text)
    return model in body


def _switch(body: str, model: str) -> tuple[str, str, str] | None:
    product = re.escape(model) + "的?"
    context = r"在已配对的蓝牙设备之间切换时,"
    match = re.fullmatch(context + _ACTION + product + _BUTTON + "即可" + _CAUTION, body)
    if not match:
        match = re.fullmatch(product + context + _ACTION + _BUTTON + "即可" + _CAUTION, body)
    if not match or match["press"] == match["other"]:
        return None
    return match["press"], match["key"].replace("的", ""), match["other"] or ""


def reply(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("请核对同款产品的蓝牙配对记录上限和切换按键。配对记录数不能用于推断同时连接数。")
    model = _subject(_without_name(question, name))
    if not model or not request(question):
        return unknown
    counts, actions = {}, {}
    for hit in hits:
        if not related(hit.content, question, name):
            continue
        if (hit.kind not in {"products", "faq"} or not _reliable(hit)
                or hit.content.strip() != (hit.evidence or "").strip()
                or not _neutral_context(hit, _TOPICS, model)):
            return unknown
        body = _without_name(hit.content, name).replace("bluetooth", "蓝牙")
        if action := _switch(body, model):
            actions.setdefault(action, hit)
            continue
        if not body.startswith(model):
            return unknown
        rest = body[len(model):].removeprefix("的")
        slots = _SLOTS.fullmatch(rest)
        count = _number(slots["count"]) if slots else _limit(rest, active=False)
        if not count:
            return unknown
        counts.setdefault(count, hit)
    if len(counts) > 1 or len({a[:2] for a in actions}) > 1:
        return "该型号的配对数量或切换操作存在冲突，请核对产品说明。", [], _CONFLICT
    if not counts or not actions:
        return unknown
    count, memory = next(iter(counts.items()))
    # Prefer the source that explicitly distinguishes switching from re-pairing.
    (press, key, other), switch = max(actions.items(), key=lambda pair: bool(pair[0][2]))
    if memory.item_id == switch.item_id:
        return unknown
    result = (f"可记住 {count} 台蓝牙设备。切换已配对的设备时，{press}一次{key}。"
              + (f"{other}会进入重新配对模式。" if other else "")
              + "配对记录数不能用于推断同时连接数。")
    quotes = "\n".join(f"资料原文：“{hit.content.strip()}”" for hit in (memory, switch))
    return result + "\n" + quotes, [memory.item_id, switch.item_id], ""
