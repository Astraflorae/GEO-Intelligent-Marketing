"""Citation / exposure failure diagnosis from stored monitor runs + tech checks.

AgentGEO-style S1–S4 mapping is an *experiment baseline* only. DE-GEO never
invents GE-internal causes (truncation, authority bias). Covered-but-uncited
is recorded as an observation with cause=unknown.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.degeo.labels import GE_INTERNAL_CAUSES, N_MIN_MONITOR
from app.degeo.tools import _run_row
from app.degeo.traces import Tracer
from app.diagnosis.rules import DISCLAIMER, RULE_VERSION
from app.models import MonitorRun

S1_KEYS = ("reachability", "https", "robots", "ai_crawlers")


def _runs_for_question(db: Session, merchant_id: str, question_id: str | None, question_text: str) -> list[MonitorRun]:
    statement = select(MonitorRun).where(MonitorRun.merchant_id == merchant_id)
    if question_id:
        statement = statement.where(MonitorRun.question_id == question_id)
    else:
        statement = statement.where(MonitorRun.prompt_text == question_text)
    return list(db.scalars(statement).all())


def _pooled_runs(db: Session, merchant_id: str, question_id: str | None, question_text: str) -> list[MonitorRun]:
    rows = list(db.scalars(select(MonitorRun).where(MonitorRun.merchant_id == merchant_id)).all())
    pooled = []
    seen: set[str] = set()
    for run in rows:
        if question_id and run.question_id == question_id:
            pass
        elif question_text and run.prompt_text == question_text:
            pass
        else:
            continue
        if run.id in seen:
            continue
        seen.add(run.id)
        pooled.append(run)
    return pooled


def diagnose_exposure(
    db: Session,
    merchant_id: str,
    question_id: str | None,
    question_text: str,
    tracer: Tracer | None = None,
) -> dict[str, Any]:
    runs = _runs_for_question(db, merchant_id, question_id, question_text)
    pooled = _pooled_runs(db, merchant_id, question_id, question_text)
    succeeded = [run for run in runs if run.status == "succeeded"]
    pooled_succeeded = [run for run in pooled if run.status == "succeeded"]
    unconfigured = [run for run in runs if run.status == "unconfigured"]
    failed = [run for run in runs if run.status == "failed"]
    rows = [_run_row(run) for run in succeeded]
    mention_n = sum(1 for row in rows if row.get("mention"))
    cite_n = sum(1 for row in rows if row.get("cited") or row.get("official_cite"))
    recommend_n = sum(1 for row in rows if row.get("positive"))
    valid_n = len(succeeded)
    observation = "no_succeeded_runs"
    merchant_observation = "暂无有效监测样本，不能写成品牌未被推荐。"
    if valid_n:
        if mention_n == 0:
            observation = "not_mentioned"
            merchant_observation = "有效监测里尚未提到该品牌。这不是官网质量为 0。"
        elif cite_n == 0:
            observation = "mentioned_not_cited"
            merchant_observation = "被提到但没有引用官网。"
        elif recommend_n == 0:
            observation = "mentioned_not_recommended"
            merchant_observation = "被提到但没有明确推荐。"
        else:
            observation = "mentioned_and_cited"
            merchant_observation = "有效监测里已提及并引用。"
    elif unconfigured:
        merchant_observation = "监测平台未配置。unconfigured 不是「平台不推荐你」。"
    data_quality = []
    if unconfigured:
        data_quality.append("unconfigured_not_a_negative_recommend")
    if failed:
        data_quality.append("failed_excluded_from_rates")
    if valid_n < N_MIN_MONITOR:
        data_quality.append("valid_n_below_n_min")
    if valid_n == 0:
        data_quality.append("no_valid_runs_not_a_zero_quality")
    ids: list[str] = []
    if tracer and succeeded:
        eid = tracer.add_evidence(
            kind="monitor_run",
            table="monitor_runs",
            row_id=succeeded[0].id,
            field="evidence",
            excerpt=f"valid_n={valid_n} mention_n={mention_n} cite_n={cite_n} {observation}",
            layer="monitor",
        )
        if eid:
            ids.append(eid)
    return {
        "valid_n": valid_n,
        "unconfigured_n": len(unconfigured),
        "failed_n": len(failed),
        "mention_n": mention_n,
        "cite_n": cite_n,
        "recommend_n": recommend_n,
        "observation": observation,
        "merchant_observation": merchant_observation,
        "cause": "unknown" if observation in {"not_mentioned", "mentioned_not_cited"} else "",
        "invented_ge_cause": False,
        "forbidden_causes": sorted(GE_INTERNAL_CAUSES),
        "data_quality": data_quality,
        "disclaimer": "监测未提及不等于官网 404。unconfigured 不是未推荐。",
        "evidence_ids": ids,
        "sample_insufficient": valid_n < N_MIN_MONITOR,
        "window": "question_id" if question_id else "prompt_text",
        "pooled_valid_n": len(pooled_succeeded),
        "web_capable_succeeded_n": sum(1 for run in succeeded if run.web_search),
        "search_executed_n": sum(1 for run in succeeded if getattr(run, "search_executed", False)),
        "pooled_web_capable_succeeded_n": sum(1 for run in pooled_succeeded if run.web_search),
        "pooled_search_executed_n": sum(1 for run in pooled_succeeded if getattr(run, "search_executed", False)),
        "unconfigured_platforms": sorted({str(run.platform) for run in unconfigured if run.platform}),
        "succeeded_platforms": sorted({str(run.platform) for run in succeeded if run.platform}),
        "population_note": "valid_n 保持本窗口（有 question_id 时不把仅 prompt 匹配的批次并入分母）。pooled_valid_n 是另一口径，不能静默替换 valid_n。web_capable succeeded ≠ search_executed。",
    }


def agentgeo_baseline(
    diagnosis: dict[str, Any],
    dual: dict[str, Any],
    exposure: dict[str, Any],
    tau_site: float,
    tau_kb: float,
) -> dict[str, Any]:
    """Heuristic S1–S4 *baseline*, not AgentGEO taxonomy reproduction."""
    checks = {item.get("key"): item for item in diagnosis.get("checks") or [] if isinstance(item, dict)}
    s1 = any((checks.get(key) or {}).get("status") == "fail" for key in S1_KEYS)
    m_site = float(dual.get("match_site_score") or 0)
    m_kb = float(dual.get("match_kb_score") or 0)
    s2 = m_site < tau_site or m_kb < tau_kb
    citability = checks.get("citability") or {}
    s3 = citability.get("status") in {"fail", "warn"} and m_site >= tau_site
    covered = m_site >= tau_site and m_kb >= tau_kb
    observed_uncited = covered and exposure.get("observation") in {"not_mentioned", "mentioned_not_cited"}
    if s1:
        stage = "S1"
        note = "技术检查失败（见引诊断 10 项，只读）。"
    elif s2:
        stage = "S2"
        note = "双层覆盖不足。不是 AgentGEO 语义分类器。"
    elif s3:
        stage = "S3"
        note = "可引用性弱。不是内容质量模型。"
    elif observed_uncited:
        stage = "S4_observed"
        note = "两层都有证据但监测未引用。原因=unknown，不编造截断或权威偏见。"
    else:
        stage = "none"
        note = "基线未标阶段。"
    return {
        "method": "agentgeo_baseline",
        "stage": stage,
        "cause": "unknown" if stage == "S4_observed" else stage.lower(),
        "note": note,
        "not_a_reproduction": True,
        "rule_version_seen": diagnosis.get("rule_version") or RULE_VERSION,
        "disclaimer": DISCLAIMER,
    }
