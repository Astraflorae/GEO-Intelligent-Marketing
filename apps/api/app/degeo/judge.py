"""Independent S2G-style structured sufficiency/gap judge (rules, no LoRA).

Schema inspired by S2G-RAG (Li et al., ACL 2026) control interface:
y = (sufficient, gaps) with evidence_ids, uncertainty, next_action.
Not a copy of nianaaa/S2G-RAG (no LICENSE) and not their Llama/LoRA judge.
"""

from __future__ import annotations

from typing import Any

from app.degeo.labels import (
    GAP_LABELS,
    MAX_GAP_RETRIEVE,
    MERCHANT_VERDICT,
    NEXT_ACTIONS,
    S2G_CATEGORIES,
    TAU_KB,
    TAU_RETRIEVE,
    TAU_SITE,
)
from app.degeo.scenes import detect_scene
from app.knowledge.limits import MAX_PAGES
from app.monitor.questions import is_vague_question


def _missing_retrieval(dual):
    retrieved = set(dual.get("retrieved_kb_ids", []))
    return [r["label"] for r in dual.get("requirements", []) if r["kb_id"] and r["kb_id"] not in retrieved]


def classify_gap(
    *,
    crawl: dict[str, Any],
    dual: dict[str, Any],
    retrieve_score: float,
    tau_site: float = TAU_SITE,
    tau_kb: float = TAU_KB,
    tau_retrieve: float = TAU_RETRIEVE,
) -> str:
    status = crawl.get("status") or "never"
    pages_ok = int(crawl.get("pages_ok") or 0)
    site_n = int(dual.get("site_n") or 0)
    m_site = float(dual.get("match_site_score") or 0)
    m_kb = float(dual.get("match_kb_score") or 0)
    requires_fact = bool(dual.get("requires_fact"))
    fact_site = bool(dual.get("fact_site"))
    fact_kb = bool(dual.get("fact_kb"))

    never_crawled = status in {"never", ""} and site_n == 0
    crawl_failed = status in {"failed", "cancelled"} and pages_ok == 0 and site_n == 0
    if never_crawled or crawl_failed or (site_n == 0 and (requires_fact or not pages_ok)):
        return "crawl_gap"

    site_ok = fact_site if requires_fact else m_site >= tau_site
    kb_ok = fact_kb if requires_fact else m_kb >= tau_kb
    if dual.get("conflict"):
        return "insufficient"
    if kb_ok and dual.get("requirements") and "retrieved_kb_ids" not in dual:
        return "insufficient"
    # An unrelated hit can have a very high lexical score. Check whether a
    # supporting item actually arrived. Offline snapshots may lack hit IDs.
    if kb_ok and "retrieved_kb_ids" in dual:
        if _missing_retrieval(dual) or not set(dual["retrieved_kb_ids"]).intersection(dual.get("supporting_kb_ids", [])):
            return "retrieve_gap"
    elif site_ok and kb_ok and retrieve_score < tau_retrieve and "supporting_kb_ids" not in dual:
        return "retrieve_gap"
    if site_ok and not kb_ok:
        if not (dual.get("sufficient_site") or fact_site or (not requires_fact and m_site >= tau_site)):
            return "insufficient"
        if requires_fact and not fact_site:
            return "insufficient"
        return "extract_gap"
    if not site_ok and kb_ok:
        if dual.get("unresolved_site"):
            return "insufficient"
        return "missing_site"
    if not site_ok and not kb_ok:
        return "insufficient"
    return "unknown"


def _verdict(label: str, dual: dict[str, Any], retrieve_score: float, tau_retrieve: float) -> str:
    if label == "crawl_gap" or dual.get("no_supply"):
        return "crawl_gap"
    if label == "unknown" and dual.get("sufficient_site") and dual.get("sufficient_kb"):
        return "covered"
    if label == "unknown" and (dual.get("fact_site") or not dual.get("requires_fact")) and (
        dual.get("fact_kb") or not dual.get("requires_fact")
    ):
        if float(dual.get("match_site_score") or 0) >= float(dual.get("tau_site") or TAU_SITE) and float(
            dual.get("match_kb_score") or 0
        ) >= float(dual.get("tau_kb") or TAU_KB):
            return "covered"
    if label == "insufficient" and (dual.get("related_site") or dual.get("related_kb")
                                    or (dual.get("match_site_score") or 0) >= (dual.get("tau_site") or TAU_SITE)):
        return "theme_only"
    if label in MERCHANT_VERDICT:
        return label
    return "unknown"


def judge(
    *,
    question: str,
    crawl: dict[str, Any],
    dual: dict[str, Any],
    retrieve_score: float,
    retrieve_ids: list[str],
    extra_retrieves_left: int,
    monitor_valid_n: int | None,
    tau_site: float = TAU_SITE,
    tau_kb: float = TAU_KB,
    tau_retrieve: float = TAU_RETRIEVE,
    question_type: str = "",
    product: str = "",
) -> dict[str, Any]:
    if is_vague_question(question, product):
        return {
            "sufficient": False,
            "gaps": [],
            "evidence_ids": [],
            "uncertainty": {"reason": "问句没有明确产品、服务或事实需求，不能据此判断抽取缺口或改站。", "n": monitor_valid_n},
            "next_action": "abstain",
            "label": "insufficient",
            "verdict": "insufficient",
            "merchant_headline": "请先完善问题对象与品类",
            "question_incomplete": True,
            "scene": "",
            "scene_kind": "",
            "scores": {"match_site": 0, "match_kb": 0, "retrieve": 0, "tau_site": tau_site, "tau_kb": tau_kb, "tau_retrieve": tau_retrieve},
            "max_gap_retrieve": MAX_GAP_RETRIEVE,
            "schema": "jianyin-s2g-rules-v2",
            "note": "模糊问句前置拦截，未改阈值。",
            "evidence_layers": {"retrieved_or_related": False, "supports_required_facts": False, "sufficient_to_answer": False},
        }
    scene = detect_scene(question, question_type)
    slot = dual.get("scene_kind") or scene.kind
    category = scene.category
    label = classify_gap(
        crawl=crawl, dual=dual, retrieve_score=retrieve_score, tau_site=tau_site, tau_kb=tau_kb, tau_retrieve=tau_retrieve
    )
    m_site = float(dual.get("match_site_score") or 0)
    m_kb = float(dual.get("match_kb_score") or 0)
    evidence_ids = list(dict.fromkeys([*(dual.get("evidence_ids") or []), *retrieve_ids]))
    crawl_bounded = bool(crawl.get("bounded")) or bool(crawl.get("hit_page_cap"))
    verdict = _verdict(label, dual, retrieve_score, tau_retrieve)
    uncertainty = {
        "n": monitor_valid_n,
        "crawl_bounded": crawl_bounded,
        "max_pages": crawl.get("max_pages") or MAX_PAGES,
        "embed_skipped": bool(dual.get("embed_skipped")),
        "reason": "",
        "no_quality_score": bool(dual.get("no_supply") or label == "crawl_gap"),
    }
    if crawl_bounded and label == "missing_site":
        uncertainty["reason"] = "仅在已采集子集未找到对应事实，不能推出整站没有该内容。"
    elif label == "crawl_gap":
        uncertainty["reason"] = "暂无可用证据。尚未采集不等于官网质量为 0，也不是整站缺失。"
    elif verdict == "covered":
        uncertainty["reason"] = "两层都有可核对事实。" + ("同源或仅供佐证，不能作为两份独立证据。" if dual.get("independent_source_n") == 1 else "")
    elif label == "retrieve_gap":
        uncertainty["reason"] = "知识库中已有可核对条目，但本次检索未返回支持条目。不能据此判断官网缺失。"
    elif label == "extract_gap":
        uncertainty["reason"] = "官网有可核对的事实，知识库未找到足够可靠的对应条目。"
    elif verdict == "theme_only":
        uncertainty["reason"] = "匹配分只说明主题相近，不能当成事实已支持。"
    elif not evidence_ids:
        uncertainty["reason"] = "没有可回指的证据行。"

    if label == "retrieve_gap":
        next_action = "retrieve" if extra_retrieves_left > 0 else "act"
        sufficient = bool(dual.get("sufficient_kb") and evidence_ids)
    elif label == "extract_gap" and dual.get("sufficient_site") and evidence_ids:
        next_action = "act"
        sufficient = True
    elif label == "missing_site" and dual.get("sufficient_kb") and dual.get("fact_kb") and evidence_ids:
        next_action = "act"
        sufficient = True
    elif label == "crawl_gap":
        next_action = "act" if crawl.get("status") in {"never", "failed", "cancelled", "completed"} else "abstain"
        sufficient = False
    elif label in {"extract_gap", "missing_site"}:
        next_action = "abstain"
        sufficient = False
        if m_site >= tau_site or dual.get("related_site") or dual.get("related_kb") or dual.get("site_n"):
            verdict = "theme_only"
            label = "insufficient"
    elif verdict == "covered":
        next_action = "diagnose"
        sufficient = bool(evidence_ids)
    elif verdict in {"theme_only", "insufficient"}:
        next_action = "abstain"
        sufficient = False
    elif m_site >= tau_site or m_kb >= tau_kb:
        next_action = "diagnose"
        sufficient = bool(evidence_ids) and label != "insufficient"
    else:
        next_action = "abstain"
        sufficient = False
        if label not in GAP_LABELS:
            label = "unknown"
        if not evidence_ids:
            label = "insufficient"
            verdict = "insufficient"

    if next_action not in NEXT_ACTIONS:
        next_action = "abstain"
    if category not in S2G_CATEGORIES:
        category = "other"

    gaps: list[dict[str, Any]] = []
    if verdict != "covered":
        target = ""
        doc = dual.get("site_doc") or dual.get("kb_doc") or {}
        if isinstance(doc, dict):
            target = str(doc.get("id") or "")
        gaps.append(
            {
                "category": category,
                "target": target,
                "slot": slot,
                "kind": dual.get("site_kind") or dual.get("kb_kind") or scene.kind,
                "description": _describe(label, m_site, m_kb, retrieve_score, verdict, scene.label),
                "label": label,
                "verdict": verdict,
            }
        )

    merchant_headline = MERCHANT_VERDICT.get(verdict) or MERCHANT_VERDICT["unknown"]
    if label == "crawl_gap":
        merchant_headline = MERCHANT_VERDICT["no_evidence"]
    if label == "insufficient" and dual.get("unresolved_site"):
        merchant_headline = "请先复核网页原文"
        uncertainty["reason"] = "网页已有相关表述，暂时无法核实适用条件。请先复核原文，再决定是否需要补充。"
    elif scene.kind == "reputation" and verdict in {"theme_only", "insufficient"}:
        reasons = []
        for key in ("site_doc", "kb_doc"):
            doc = dual.get(key) or {}
            if isinstance(doc, dict):
                reasons.extend(doc.get("reject_reasons") or [])
        region = str(dual.get("scene_region") or scene.region or "")
        extra = f"若问了{region}，证据必须能解释该地域口碑。" if region else "一般口碑同样需要可解释的消费者评价，不能只用品牌名或公司简介。"
        uncertainty["reason"] = "；".join(dict.fromkeys(reasons)) or f"公司自评、荣誉或品牌名不能当作消费者口碑。{extra}"
    elif verdict == "theme_only" and not uncertainty.get("reason"):
        uncertainty["reason"] = "匹配分只说明主题相近，不能当成事实已支持。"
    elif verdict in {"theme_only", "insufficient"}:
        reasons = []
        for key in ("site_doc", "kb_doc"):
            doc = dual.get(key) or {}
            if isinstance(doc, dict):
                reasons.extend(doc.get("reject_reasons") or [])
        if reasons:
            uncertainty["reason"] = "；".join(dict.fromkeys(reasons))

    details = {}
    evidence_layers = dual.get("evidence_layers")
    if dual.get("requirements"):
        evidence_layers = {**(evidence_layers or {}), "sufficient_to_answer": verdict == "covered"}
        missing = {**dual["missing_requirements"], "retrieval": _missing_retrieval(dual)}
        scope = dual["scope_check"]
        summary = [scope["reason"]] if not scope["linked"] else []
        for key, source in (("site", "官网"), ("kb", "知识库"), ("retrieval", "本次检索")):
            if missing[key]:
                summary.append(source + "未核实" + "、".join(missing[key]))
        if not summary:
            summary.append("营业与服务信息按各项证据共同核对，不保证实时可用。")
        if scope["basis"] == "corroborated_single_address":
            summary.append("同商家官网和知识库仅发现一个一致地址与时段，据此推断同店，仍需核实。")
        uncertainty["reason"] = "。".join(summary)
        details = {"missing_requirements": missing, "scope_check": scope, "requirements": dual["requirements"]}
        for gap in gaps:
            gap["missing_requirements"] = missing
            gap["description"] = uncertainty["reason"]
    return {
        **details, "sufficient": bool(sufficient),
        "gaps": gaps,
        "evidence_ids": evidence_ids,
        "uncertainty": uncertainty,
        "next_action": next_action,
        "label": label,
        "verdict": verdict,
        "merchant_headline": merchant_headline,
        "scene": dual.get("scene") if details else scene.label,
        "scene_kind": slot if details else scene.kind,
        "scores": {
            "match_site": m_site,
            "match_kb": m_kb,
            "retrieve": round(float(retrieve_score), 4),
            "tau_site": tau_site,
            "tau_kb": tau_kb,
            "tau_retrieve": tau_retrieve,
            "fact_site": 1.0 if dual.get("fact_site") else 0.0,
            "fact_kb": 1.0 if dual.get("fact_kb") else 0.0,
        },
        "max_gap_retrieve": MAX_GAP_RETRIEVE,
        "schema": "jianyin-s2g-rules-v2",
        "note": "规则版 sufficiency/gap，不是 S2G-RAG LoRA 复现。相似度仅用于排序，以可回指的事实为准。",
        "evidence_layers": evidence_layers
        or {
            "retrieved_or_related": m_site >= tau_site or m_kb >= tau_kb,
            "supports_required_facts": bool(dual.get("fact_site") or dual.get("fact_kb")),
            "sufficient_to_answer": verdict == "covered",
        },
    }


def _describe(label: str, m_site: float, m_kb: float, retrieve: float, verdict: str, scene: str) -> str:
    return f"{scene} · {verdict}/{label}：m_site={m_site:.2f} m_kb={m_kb:.2f} retrieve={retrieve:.2f}"
