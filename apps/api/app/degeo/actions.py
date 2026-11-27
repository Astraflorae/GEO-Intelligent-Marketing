"""Structured actions with an evidence contract. Never publishes merchant sites."""

from __future__ import annotations

from typing import Any

from app.degeo.labels import ACTION_COST, ACTION_FAMILY, ACTION_TYPES, N_MIN_MONITOR, TECH_ACTION
from app.diagnosis.advise import suggestion as tech_suggestion

WEIGHTS = {"s": 1.0, "c": 1.0, "e": 1.0, "g": 1.0, "r": 0.5, "k": 1.0, "u": 0.5}


def _evidence_ok(ids: list[str]) -> bool:
    return bool(ids)


def _action(
    action_type: str,
    claim: str,
    evidence_ids: list[str],
    *,
    layer: str,
    scores: dict[str, float],
    target_ids: list[str] | None = None,
    auto_publish: bool = False,
) -> dict[str, Any]:
    if action_type not in ACTION_TYPES:
        action_type = "do_not_act"
    if not _evidence_ok(evidence_ids) and action_type != "do_not_act":
        return {
            "type": "do_not_act",
            "claim": "没有可回指证据，不能建议动作。",
            "status": "insufficient",
            "evidence_ids": [],
            "layer": layer,
            "auto_publish": False,
            "family": "none",
            "cost": 0,
            "scores": scores,
            "target_ids": [],
        }
    return {
        "type": action_type,
        "claim": claim,
        "status": "fact" if _evidence_ok(evidence_ids) else "insufficient",
        "evidence_ids": evidence_ids,
        "layer": layer,
        "auto_publish": False,
        "family": ACTION_FAMILY.get(action_type, "none"),
        "cost": ACTION_COST.get(action_type, 1),
        "scores": scores,
        "target_ids": target_ids or [],
        "human_only": action_type == "publish_on_site",
    }


def instantiate(
    *,
    judge_out: dict[str, Any],
    diagnosis: dict[str, Any],
    exposure: dict[str, Any],
    crawl: dict[str, Any],
    dual: dict[str, Any],
    question: str,
) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    label = str(judge_out.get("label") or "unknown")
    evidence_ids = list(judge_out.get("evidence_ids") or [])
    m_site = float(dual.get("match_site_score") or 0)
    m_kb = float(dual.get("match_kb_score") or 0)
    g = 1.0 if label == "missing_site" else 0.6 if label in {"extract_gap", "retrieve_gap", "crawl_gap"} else 0.0
    valid_n = int(exposure.get("valid_n") or 0)
    mention_n = int(exposure.get("mention_n") or 0)
    e = 0.0 if valid_n <= 0 else 1.0 - (mention_n / valid_n)
    sigma = (1 / (valid_n ** 0.5)) if valid_n else 1.0

    if diagnosis.get("ok"):
        for check in diagnosis.get("checks") or []:
            if check.get("status") not in {"fail", "warn"}:
                continue
            key = str(check.get("key") or "")
            action_type = TECH_ACTION.get(key, "do_not_act")
            check_ids = [eid for eid in (diagnosis.get("evidence_ids") or [])]
            text = check.get("suggestion") or tech_suggestion(key, check.get("status") or "")
            s = max(0.0, (int(check.get("max_score") or 0) - int(check.get("score") or 0)) / 100)
            actions.append(
                _action(
                    action_type,
                    text or f"技术项 {key} 需要人工处理。",
                    check_ids,
                    layer="tech",
                    scores={"s": s, "c": 0.2, "e": e, "g": 0.0, "r": 0.0, "k": ACTION_COST.get(action_type, 1) / 3, "u": s * 0.2, "sigma": sigma},
                    target_ids=[str(check.get("id") or "")],
                )
            )

    if label == "crawl_gap":
        ids = list(crawl.get("evidence_ids") or evidence_ids)
        if not ids and crawl.get("job_id"):
            ids = evidence_ids
        actions.append(
            _action(
                "recrawl",
                "采集没有可用官网正文。请在授权范围内重新采集；10 页上限不是整站不存在。",
                ids or evidence_ids,
                layer="site",
                scores={"s": 0.4, "c": 1.0, "e": e, "g": g, "r": 0.0, "k": 2 / 3, "u": 0.4, "sigma": sigma},
            )
        )
    elif label == "extract_gap":
        target = []
        doc = dual.get("site_doc") or {}
        if isinstance(doc, dict) and doc.get("id"):
            target = [str(doc["id"])]
        actions.append(
            _action(
                "fix_extract",
                "官网层已有可匹配段落，知识条目未覆盖。优先检查抽取与入库，而不是改监测文案。",
                evidence_ids,
                layer="kb",
                scores={"s": 0.3, "c": 0.8, "e": e, "g": g, "r": 0.2, "k": 2 / 3, "u": 0.24, "sigma": sigma},
                target_ids=target,
            )
        )
    elif label == "retrieve_gap":
        actions.append(
            _action(
                "clarify_entity",
                "供给扫描已覆盖，检索未命中。可人工核对条目关键词，而不是假设生成引擎截断。",
                evidence_ids,
                layer="kb",
                scores={"s": 0.2, "c": 0.5, "e": e, "g": g, "r": 0.1, "k": 2 / 3, "u": 0.1, "sigma": sigma},
            )
        )
    elif label == "missing_site":
        if m_kb >= float(dual.get("tau_kb") or 0.25) and m_site < float(dual.get("tau_site") or 0.25):
            kb_doc = dual.get("kb_doc") or {}
            actions.append(
                _action(
                    "publish_on_site",
                    f"知识库已有可引用内容，已爬官网子集未覆盖「{question[:40]}」。请人工把可引用句发布到官网。系统不会改站。",
                    evidence_ids,
                    layer="site",
                    scores={"s": 0.4, "c": 0.8, "e": e, "g": 1.0, "r": 0.1, "k": 2 / 3, "u": 0.32, "sigma": sigma},
                    target_ids=[str(kb_doc.get("id") or "")] if isinstance(kb_doc, dict) else [],
                )
            )
        else:
            actions.append(
                _action(
                    "add_citability_block",
                    "已爬官网子集缺少该意图的可引用句。不要把有限采集写成整站没有。",
                    evidence_ids,
                    layer="site",
                    scores={"s": 0.35, "c": 0.7, "e": e, "g": 1.0, "r": 0.0, "k": 2 / 3, "u": 0.25, "sigma": sigma},
                )
            )

    if exposure.get("sample_insufficient") or valid_n < N_MIN_MONITOR:
        mon_ids = list(exposure.get("evidence_ids") or [])
        if mon_ids or exposure.get("unconfigured_n"):
            actions.append(
                _action(
                    "add_monitor_sample",
                    "监测 succeeded 样本不足或平台未配置。动作是补测/配置，不是改内容。unconfigured ≠ 未推荐。",
                    mon_ids or evidence_ids,
                    layer="monitor",
                    scores={"s": 0.2, "c": 0.3, "e": e, "g": 0.0, "r": 0.0, "k": 1.0, "u": 0.0, "sigma": sigma},
                )
            )

    if not actions or (judge_out.get("next_action") == "abstain" and not judge_out.get("sufficient")):
        actions.append(
            _action(
                "do_not_act",
                "证据不足，本轮不建议改写或发布。",
                evidence_ids,
                layer="none",
                scores={"s": 0.0, "c": 0.0, "e": e, "g": 0.0, "r": 0.0, "k": 0.0, "u": 0.0, "sigma": sigma},
            )
        )

    ranked = rank_actions(actions)
    for item in ranked:
        item["auto_publish"] = False
        item["policy"] = "never_modify_merchant_site"
    return ranked


def score_action(item: dict[str, Any], weights: dict[str, float] | None = None) -> float:
    w = weights or WEIGHTS
    x = item.get("scores") or {}
    s = float(x.get("s") or 0)
    c = float(x.get("c") or 0)
    e = float(x.get("e") or 0)
    g = float(x.get("g") or 0)
    r = float(x.get("r") or 0)
    k = float(x.get("k") or 0)
    u = float(x.get("u") or 0)
    value = w["s"] * s + w["c"] * c + w["e"] * e + w["g"] * g + w["r"] * r - w["k"] * k + w["u"] * u
    item["score"] = round(value, 4)
    item["score_breakdown"] = {"s": s, "c": c, "e": e, "g": g, "r": r, "k": k, "u": u, "S": item["score"], "lambda": 0}
    return item["score"]


def rank_actions(actions: list[dict[str, Any]], delta: float = 0.35) -> list[dict[str, Any]]:
    remaining = list(actions)
    for item in remaining:
        score_action(item)
    ordered: list[dict[str, Any]] = []
    used_family: set[str] = set()
    while remaining:
        remaining.sort(key=lambda item: item.get("score") or 0, reverse=True)
        chosen = remaining.pop(0)
        ordered.append(chosen)
        family = chosen.get("family") or ""
        if family and family != "none":
            used_family.add(family)
            for other in remaining:
                if other.get("family") == family:
                    other["score"] = round(float(other.get("score") or 0) * (1 - delta), 4)
    return ordered
