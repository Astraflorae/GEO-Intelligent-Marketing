"""Resolve Bluetooth pairing capacity and switching instructions together."""
import re

from app.qa.device_capabilities import _COUNT, _limit
from app.qa.implicit_mouse import _AMBIGUOUS, _SUBJECT
from app.qa.scope_support import (
    Reply, _CONFLICT, _CONDITIONAL, _PRODUCT_TOPICS, _QUALIFIER, _codes, _compact,
    _neutral_context, _number, _reliable, _uncertain, _without_name,
)
from app.retrieval.evidence_builder import EvidenceHit

_TOPICS = _PRODUCT_TOPICS | {"蓝牙", "蓝牙配对", "配对记录", "设备切换", "蓝牙切换", "按键说明"}
_MEMORY = re.compile(r"记住|记忆|记(?=几|多少)|保留|保存|存储|槽位|配对|配好(?:对|蓝牙)")
_SWITCH = re.compile(r"切换|换到|换成|换设备|按哪")
_ASK_SWITCH = (
    r"[,、?]?(?:在(?:已配对的)?设备之间)?"
    r"(?:(?:怎么|如何|怎样)切换(?:设备|到另一台)?|(?:想)?换到另一台(?:用)?(?:得|要)?按(?:哪儿|哪里|哪个键))"
    r"(?:呀|啊|呢)?"
)
_ASK = re.compile(
    r"(?:我(?:手头|手上|有)(?:有)?(?:好几|多|几)台(?:电脑|设备),)?"
    r"(?P<model>[a-z0-9\u4e00-\u9fff_-]{1,24}?)的?"
    r"(?:用蓝牙|蓝牙模式下?)?(?:最多)?(?:能|可以|可)?(?:最多)?"
    r"(?:(?:记住|记忆|保留|保存|存储)(?:几|多少)台(?:蓝牙设备|设备的蓝牙配对记录|设备)"
    r"|(?:跟|和)(?:几|多少)台(?:电脑|设备)?配好对留着)"
    + _ASK_SWITCH
)
_SLOTS = re.compile(
    rf"蓝牙(?:模式)?(?:设有|有|提供)(?P<count>{_COUNT})个独立的?配对槽位,"
    r"每个槽位(?:可以|可|能)记住(?:一|1)台设备"
)
_ACTION = r"(?P<press>短按|长按)(?:一次|1次)?"
_BUTTON = r"(?P<key>(?:底部|侧面|背面)的?(?:圆键|切换键|蓝牙键|配对键))"
_CAUTION = r"(?:,(?P<other>长按|短按)会进入重新配对模式)?"
_UNNAMED = re.compile(
    r"(?:(?:这款|这只|这个)?(?:无线)?鼠标的?)?"
    r"(?:(?:用)?蓝牙(?:模式下?)?(?:最多)?(?:能|可以|可)?(?:最多)?"
    r"(?:记住?|记忆|保存|保留|存储)(?:几|多少)台(?:设备|电脑|蓝牙设备)?(?:的配对(?:信息|记录))?"
    r"|(?:最多)?(?:能|可以|可)?(?:最多)?(?:记住?|记忆|保存|保留|存储)(?:几|多少)台蓝牙设备"
    rf"|我(?:手头|手上)?有(?P<wanted>{_COUNT})台(?:笔记本|电脑|设备),"
    r"(?:可以|能)都(?:配好蓝牙留着|保留蓝牙配对记录)吗)"
    + _ASK_SWITCH
)
_STATED = re.compile(
    rf"(?:能|可以|可)(?:记住|记忆|保留|保存|存储)(?P<count>{_COUNT})台蓝牙设备(?:的配对(?:信息|记录))?"
)
_DIRECT = re.compile(
    _ACTION + _BUTTON + r"(?:就能|即可|可以|可|能)在已配对的蓝牙设备之间切换" + _CAUTION
)
_PAIRING_CUE = re.compile(r"蓝牙|bluetooth|配对|连接|切换|换到|切到|通道|槽位|配好|记住|记忆|保存|存储|保留|短按|长按")


def _unnamed(question: str, name: str = "") -> re.Match | None:
    q = re.sub(r"^(?:请问|想问一下),?", "", _compact(question))
    return _UNNAMED.fullmatch(_without_name(q, name).replace("bluetooth", "蓝牙"))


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
    if _unnamed(question, name):
        # Even a different mouse listed only in a warranty can make the subject ambiguous.
        return bool("鼠标" in body or _codes(text) or _PAIRING_CUE.search(body))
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


def _mouse_clause(hit: EvidenceHit) -> tuple[str, str] | None:
    """Bind a complete clause to an explicitly named mouse, even after a press instruction."""
    body = _compact(hit.content)
    offset = re.match(r"(?:(?:短按|长按)(?:一次|1次)?)?", body).end()
    identity = _SUBJECT.match(body, offset)
    if not identity or body.count("鼠标") != 1:
        return None
    model = identity["model"]
    if (_QUALIFIER.search(model) or _AMBIGUOUS.search(model) or _CONDITIONAL.search(model)
            or re.search(r"普通|各款|品牌|系列|设备|充电|基础款|标准款|某款|一款|首批|入门款", model)
            or not re.search(r"[a-z一-鿿]", model)
            or re.search(r"[a-z0-9_-]\s+[a-z0-9_-]", hit.content, re.I)
            or len(_codes(model)) > 1 or set(_codes(body)) != set(_codes(model))
            or not _neutral_context(hit, _TOPICS, model)
            or (hit.snippet or hit.content).strip() != hit.content.strip()):
        return None
    return model, body[:offset] + body[identity.end():].removeprefix("的").replace("bluetooth", "蓝牙")


def reply(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("请核对同款产品的蓝牙配对记录上限和切换按键。配对记录数不能用于推断同时连接数。")
    unspecified = _unnamed(question, name)
    model = _subject(_without_name(question, name))
    if (not model and not unspecified) or not request(question):
        return unknown
    if unspecified:
        model = ""
        unknown = _uncertain("请提供所问鼠标的型号和版本，以核对配对记录与切换按键。配对记录数不能用于推断同时连接数。")
        if len({h.merchant_id for h in hits}) != 1 or re.search(r"\d\s+\d", question):
            return unknown
    counts, actions = {}, {}
    explicit_limit = False
    for hit in hits:
        if not related(hit.content, question, name):
            continue
        if (hit.kind not in {"products", "faq"} or not _reliable(hit)
                or hit.content.strip() != (hit.evidence or "").strip()):
            return unknown
        if unspecified:
            clause = _mouse_clause(hit)
            if not clause or not hit.merchant_id or hit.merchant_name != name:
                return unknown
            subject, rest = clause
            if model and subject != model:
                return unknown
            model = subject
            if not _PAIRING_CUE.search(rest):
                continue
            if match := _DIRECT.fullmatch(rest):
                if match["press"] == match["other"]:
                    return unknown
                action = match["press"], match["key"].replace("的", ""), match["other"] or ""
                actions.setdefault(action, hit)
                continue
            if match := _STATED.fullmatch(rest):
                counts.setdefault(_number(match["count"]), hit)
                continue
        else:
            if not _neutral_context(hit, _TOPICS, model):
                return unknown
            body = _without_name(hit.content, name).replace("bluetooth", "蓝牙")
            if action := _switch(body, model):
                actions.setdefault(action, hit)
                continue
            if not body.startswith(model):
                return unknown
            rest = body[len(model):].removeprefix("的")
        slots = _SLOTS.fullmatch(rest)
        count = _number(slots["count"]) if slots else _limit(rest.replace("配对信息", "配对记录"), active=False)
        if not count:
            return unknown
        # Prefer a stated limit to a supported count when both are available.
        if count not in counts or not explicit_limit:
            counts[count] = hit
        explicit_limit = True
    if len(counts) > 1 or len({a[:2] for a in actions}) > 1:
        return "该型号的配对数量或切换操作存在冲突，请核对产品说明。", [], _CONFLICT
    if not counts or not actions:
        return unknown
    count, memory = next(iter(counts.items()))
    if unspecified and (count < 2 or ("最多" in question and not explicit_limit)
                        or (unspecified["wanted"] and _number(unspecified["wanted"]) > count)):
        # A stated capacity need not be an upper bound.
        return unknown
    # Prefer the source that explicitly distinguishes switching from re-pairing.
    (press, key, other), switch = max(actions.items(), key=lambda pair: bool(pair[0][2]))
    if memory.item_id == switch.item_id:
        return unknown
    result = (f"可记住 {count} 台蓝牙设备。切换已配对的设备时，{press}一次{key}。"
              + (f"{other}会进入重新配对模式。" if other else "")
              + "配对记录数不能用于推断同时连接数。")
    if unspecified:
        label = re.match(re.escape(model), "".join(memory.content.split()), re.I)
        result = f"仅适用于原文中的{label[0] if label else model}鼠标。" + result
    quotes = "\n".join(f"资料原文：“{hit.content.strip()}”" for hit in (memory, switch))
    return result + "\n" + quotes, [memory.item_id, switch.item_id], ""
