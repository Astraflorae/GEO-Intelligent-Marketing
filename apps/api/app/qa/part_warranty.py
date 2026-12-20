"""Pair two explicit, independently scoped warranty clauses without inferring missing terms."""
import re

from app.qa.scope_support import (
    Reply, _CONFLICT, _PRODUCT_TOPICS, _QUALIFIER, _compact, _neutral_context,
    _number, _reliable, _uncertain,
)
from app.retrieval.evidence_builder import EvidenceHit

_BODY = r"(?:主机|本体|整机)"
_ASK = r"(?:又|各自|分别|各)?(?:可以|能)?(?:保修|质保|保)(?:期)?(?:是|有)?(?:多久|多长时间|几个月|几年|多少个月)(?:呀|呢|啊)?"
_QUESTION = re.compile(
    rf"(?:请问,?)?(?P<model>[a-z0-9一-鿿_-]{{1,24}}?)(?:的)?(?:无线)?(?:鼠标)?的?{_BODY}"
    rf"(?:{_ASK})?(?:和|与|及|、|,|以及)(?:随附|附赠|赠送|送|随盒附赠|附带)的?(?:那根)?充电线{_ASK}"
)
_TOPICS = _PRODUCT_TOPICS | {"售后", "售后服务", "保修", "保修政策", "保修说明", "质保"}
_WARRANTY = re.compile(r"保修|质保|不保|免保|拒保|延保|无保|保外|包修|保固|保期|保[一二两三四五六七八九十0-9]")
_EXCLUSION = re.compile(r"(?:本体|主机|整机|附件|配件|充电线|线材).*(?:不含|不在|除外|例外|另计|仅限|不适用)")
_TERM = r"(?P<n>[1-9]\d{0,2}|[一二两三四五六七八九十]{1,3})(?P<unit>个月|年)"
_PERIOD = re.compile(
    r"(?:自|从)(?P<start>签收|购买|收货|开票|激活|发货|付款|下单)(?:之?日)?起(?:算)?,?"
    r"(?:(?:可)?享受|(?:可)?享有)?(?P<before>(?:保修|质保)(?:期(?:为)?)?)?"
    + _TERM + r"(?P<after>的?(?:保修|质保)(?:服务)?)?"
)


def request(question: str) -> bool:
    q = _compact(question)
    return bool("充电线" in q and re.search(_BODY, q) and re.search(r"保修|质保|保几|保多久|保多少", q))


def related(text: str, question: str) -> bool:
    # A generic exclusion may not name either part. Do not hide such exceptions.
    body = _compact(text)
    return request(question) and bool(_WARRANTY.search(body) or _EXCLUSION.search(body))


def reply(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("请核对同一型号鼠标主机和随附充电线各自的保修期限、购买渠道及起算日。")
    q = _compact(question)
    if name and q.startswith(_compact(name)):
        q = q[len(_compact(name)):].lstrip("的:")
    match = _QUESTION.fullmatch(q)
    if not match or _QUALIFIER.search(match["model"]) or re.search(r"和|与|及|这款|那款|本店|另购", match["model"]):
        return unknown
    model = match["model"]
    pattern = re.compile(
        rf"(?:本店售出的|本店销售的)?{re.escape(model)}的?(?:(?:无线)?鼠标)?的?{_BODY}"
    )
    cable = re.compile(rf"{re.escape(model)}(?:鼠标)?的?(?:随附|附赠|赠送|附带)的?充电线(?:单独计算保修期,)?")
    if len({h.merchant_id for h in hits}) != 1 or any(h.merchant_name != name for h in hits):
        return unknown
    terms = {}
    for hit in hits:
        if not related(hit.content, question):
            continue
        if (hit.kind not in {"faq", "products"} or not _reliable(hit)
                or not _neutral_context(hit, _TOPICS, model)
                or hit.content.strip() != (hit.evidence or "").strip()):
            return unknown
        text = _compact(hit.content)
        part = pattern.match(text) or cable.match(text)
        if not part:
            return unknown
        label = "鼠标主机" if part.re is pattern else "随附充电线"
        duration = _PERIOD.fullmatch(text[part.end():])
        if not duration or bool(duration["before"]) == bool(duration["after"]):
            return unknown
        months = _number(duration["n"]) * (12 if duration["unit"] == "年" else 1)
        if not 0 < months <= 240:
            return unknown
        value = months, duration["start"]
        if label in terms and terms[label][0] != value:
            return f"{label}的保修期限或起算日存在冲突，请核对原文。", [], _CONFLICT
        terms.setdefault(label, (value, hit))
    if len(terms) != 2 or len({h.item_id for _, h in terms.values()}) != 2:
        return unknown
    lines = ["按本店售出且随附该充电线的情况计算。"]
    ids = []
    for label in ("鼠标主机", "随附充电线"):
        (months, start), hit = terms[label]
        lines.append(f"{label}自{start}之日起保修 {months} 个月。")
        ids.append(hit.item_id)
    lines.extend(f"资料原文：“{terms[label][1].content.strip()}”" for label in ("鼠标主机", "随附充电线"))
    return "\n".join(lines), ids, ""
