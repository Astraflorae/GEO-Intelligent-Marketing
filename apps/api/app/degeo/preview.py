"""Run the normal diagnosis on a pair of supplied excerpts, without saving or publishing."""
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.degeo import call_window, product_scope
from app.degeo.actions import instantiate
from app.degeo.evidence import Doc, match_documents
from app.degeo.judge import judge


class PreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    merchant_id: UUID
    question: str = Field(min_length=2, max_length=300)
    page: str = Field(min_length=1, max_length=1500)
    knowledge: str = Field(min_length=1, max_length=1500)


def _layer(dual, key, content, query, question):
    row = dual.get(key + "_doc") or {}
    sufficient = bool(dual.get("sufficient_" + key))
    reasons = list(row.get("reject_reasons") or [])
    checks = []
    if query and dual["scene_kind"] == "contact":
        checks = call_window.assess(query, content).checks
    elif dual.get("requirements"):
        for requirement in dual["requirements"]:
            matched = bool(requirement.get(key + "_id"))
            checks.append(dict(label=requirement["label"], ok=matched,
                               value="已找到对应原文" if matched else "缺少直接依据"))
    elif dual["scene_kind"] == "products":
        checks = product_scope.detail_checks(question, content)
    if not sufficient and not reasons:
        reasons = ["摘录没有完整说明所问事实和适用条件。"]
    return dict(sufficient=sufficient, checks=checks, reasons=list(dict.fromkeys(reasons)))


def preview(body: PreviewIn, merchant_name: str) -> dict:
    # Model the stated roles only for this request. No approval records,
    # merchant documents, crawl data or tasks are created by this endpoint.
    site = Doc("page", "page_passages", "passage", "site", body.page, "official_site", "",
               extra={"freshness_status": "fresh"})
    kb = Doc("provided", "knowledge_items", "item", "kb", body.knowledge, "manual", "",
             extra={"review_status": "confirmed", "freshness_status": "fresh"})
    return compare_documents(body.merchant_id, body.question, merchant_name, site, kb)


def compare_documents(merchant_id: UUID, q: str, merchant_name: str, site: Doc, kb: Doc) -> dict:
    """Check one pair using the provenance of the supplied documents."""
    dual = match_documents(q, [site], [kb], merchant_name=merchant_name)
    dual["retrieved_kb_ids"] = [kb.row_id]
    supply = dict(status="completed", pages_ok=1, bounded=True)
    decision = judge(question=q, crawl=supply, dual=dual, retrieve_ids=[kb.row_id], retrieve_score=1,
                     extra_retrieves_left=0, monitor_valid_n=None)
    actions = instantiate(judge_out=decision, diagnosis={}, exposure={}, crawl=supply, dual=dual, question=q)
    verdict = decision.get("verdict") or "insufficient"
    conflict = bool(dual.get("conflict"))
    proposes = (verdict == "missing_site" and not conflict and any(
        a["type"] == "publish_on_site" and a.get("auto_publish") is False and kb.row_id in a["evidence_ids"]
        for a in actions))
    query = call_window.request(q, merchant_name=merchant_name)
    if conflict:
        title = "两份资料存在冲突"
        explanation = "同一条件下的说法不一致，当前无法确定应采用哪一条。"
        next_step = "保留网页原文，先核实资料的生效日期和适用范围。"
    elif proposes:
        title = "建议人工核实后补充网页"
        explanation = "知识摘录能支持回答，当前网页摘录缺少相应依据。仍需检查网页其他位置。"
        if query:
            info = call_window.assess(query, kb.content)
            facts = "，".join(c["label"] + "为 " + c["value"] for c in info.checks[1:] if c["ok"])
            explanation = f"知识摘录给出的{facts}。网页摘录没有完整说明对应的预约安排。"
        next_step = "请核对来源和时效。确认网页确有遗漏后，在获准的副本中补充原句，再用同一问题核对。"
    elif verdict == "covered":
        title = "两份摘录都能支持回答"
        explanation = "网页和知识摘录均提供了所问条件的依据。"
        next_step = "保留网页原文。资料变更后再核对。"
    elif verdict == "extract_gap":
        title = "先检查知识摘录"
        explanation = "网页有对应依据，知识摘录未能支持完整回答。"
        next_step = "保留网页原文，检查知识条目是否遗漏了必要条件。"
    else:
        title = "证据不足，暂缓修改"
        explanation = "目前无法确认两份资料是否满足同一条件。"
        next_step = "保留网页原文，补充缺少的上下文或核对限制条件后重试。"
    if dual.get("duplicate_layers"):
        next_step += " 两份材料可能同源或原文重合，不能作为两处独立佐证。"
    return dict(merchant_id=str(merchant_id), verdict=verdict, conflict=conflict, proposes_change=proposes,
                title=title, explanation=explanation, next_step=next_step,
                site=_layer(dual, "site", site.content, query, q), knowledge=_layer(dual, "kb", kb.content, query, q))
