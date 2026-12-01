"""Structured actions with an evidence contract. Never publishes merchant sites."""

from __future__ import annotations

from typing import Any

from app.degeo.labels import ACTION_COST, ACTION_FAMILY, ACTION_TYPES, ABC_LABEL, N_MIN_MONITOR, TASK_ABC, TECH_ACTION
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
    stream: str = "knowledge",
    scene: str = "",
    title: str = "",
) -> dict[str, Any]:
    if action_type not in ACTION_TYPES:
        action_type = "do_not_act"
    abc = TASK_ABC.get(action_type, "C")
    if not _evidence_ok(evidence_ids) and action_type != "do_not_act":
        return {
            "type": "do_not_act",
            "claim": "没有可回指证据，不能建议动作。",
            "status": "insufficient",
            "evidence_ids": [],
            "layer": layer,
            "auto_publish": False,
            "family": "none",
            "abc": "C",
            "abc_label": ABC_LABEL["C"],
            "stream": "monitor",
            "cost": 0,
            "scores": scores,
            "target_ids": [],
            "scene": scene,
            "title": title or "证据不足",
        }
    return {
        "type": action_type,
        "claim": claim,
        "status": "fact" if _evidence_ok(evidence_ids) else "insufficient",
        "evidence_ids": evidence_ids,
        "layer": layer,
        "auto_publish": False,
        "family": ACTION_FAMILY.get(action_type, "none"),
        "abc": abc,
        "abc_label": ABC_LABEL.get(abc, abc),
        "stream": stream,
        "cost": ACTION_COST.get(action_type, 1),
        "scores": scores,
        "target_ids": target_ids or [],
        "human_only": action_type == "publish_on_site",
        "scene": scene,
        "title": title or claim[:40],
        "geo_uplift": None,
        "effect_claimed": False,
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
    verdict = str(judge_out.get("verdict") or label)
    scene = str(judge_out.get("scene") or dual.get("scene") or "")
    evidence_ids = list(judge_out.get("evidence_ids") or [])
    m_site = float(dual.get("match_site_score") or 0)
    m_kb = float(dual.get("match_kb_score") or 0)
    g = 1.0 if label == "missing_site" else 0.6 if label in {"extract_gap", "retrieve_gap", "crawl_gap"} else 0.0
    valid_n = int(exposure.get("valid_n") or 0)
    mention_n = int(exposure.get("mention_n") or 0)
    e = 0.0 if valid_n <= 0 else max(0.0, 1.0 - (mention_n / valid_n))
    sigma = (1 / (valid_n ** 0.5)) if valid_n else 1.0
    no_crawl = (crawl.get("status") or "never") in {"never", ""} or dual.get("no_supply")
    diagnosis_ok = bool(diagnosis.get("ok"))

    if diagnosis_ok and not no_crawl:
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
                    text or f"技术项 {key} 需要人工处理。这是官网技术项，不是知识缺口。",
                    check_ids,
                    layer="tech",
                    scores={"s": s, "c": 0.2, "e": e, "g": 0.0, "r": 0.0, "k": ACTION_COST.get(action_type, 1) / 3, "u": s * 0.2, "sigma": sigma},
                    target_ids=[str(check.get("id") or "")],
                    stream="tech",
                    scene=scene,
                    title=f"官网技术：{check.get('title') or key}",
                )
            )

    if label == "crawl_gap":
        ids = list(crawl.get("evidence_ids") or evidence_ids)
        recrawl_abc_type = "recrawl"
        claim = "尚未采集到可用官网正文。请在授权范围内采集；这不是官网质量为 0，也不是整站不存在。"
        if (crawl.get("status") or "never") in {"never", ""}:
            stream = "monitor"
        else:
            stream = "knowledge"
        actions.append(
            _action(
                recrawl_abc_type,
                claim,
                ids or evidence_ids,
                layer="site",
                scores={"s": 0.4, "c": 1.0, "e": e, "g": g, "r": 0.0, "k": 2 / 3, "u": 0.4, "sigma": sigma},
                stream=stream,
                scene=scene,
                title="采集可用官网正文",
            )
        )
        if actions:
            actions[-1]["abc"] = "C" if stream == "monitor" else "B"
            actions[-1]["abc_label"] = ABC_LABEL[actions[-1]["abc"]]
    elif label == "extract_gap":
        target = []
        doc = dual.get("site_doc") or {}
        if isinstance(doc, dict) and doc.get("id"):
            target = [str(doc["id"])]
        kind = str(dual.get("site_kind") or judge_out.get("scene_kind") or "")
        actions.append(
            _action(
                "fix_extract",
                f"官网层已有可核对事实（类型 {kind or '未知'}），知识条目未覆盖。优先检查抽取与入库，而不是改监测文案。",
                evidence_ids,
                layer="kb",
                scores={"s": 0.3, "c": 0.8, "e": e, "g": g, "r": 0.2, "k": 2 / 3, "u": 0.24, "sigma": sigma},
                target_ids=target,
                stream="knowledge",
                scene=scene,
                title="把官网事实写入知识库",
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
                stream="knowledge",
                scene=scene,
                title="核对检索关键词",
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
                    stream="knowledge",
                    scene=scene,
                    title="人工把可引用句放到官网",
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
                    stream="knowledge",
                    scene=scene,
                    title="补充可引用段落（人工）",
                )
            )
    elif verdict == "theme_only" or label == "insufficient":
        actions.append(
            _action(
                "do_not_act",
                "只检索到主题相近内容，没有可核对事实，本轮不建议改写或发布。",
                evidence_ids,
                layer="none",
                scores={"s": 0.0, "c": 0.0, "e": e, "g": 0.0, "r": 0.0, "k": 0.0, "u": 0.0, "sigma": sigma},
                stream="monitor",
                scene=scene,
                title="证据不足，暂不行动",
            )
        )

    if exposure.get("sample_insufficient") or valid_n < N_MIN_MONITOR:
        if exposure.get("unconfigured_n") or valid_n == 0:
            mon_ids = list(exposure.get("evidence_ids") or [])
            actions.append(
                _action(
                    "add_monitor_sample",
                    "监测 succeeded 样本不足或平台未配置。动作是补测/配置，不是「品牌未被推荐」，也不是改内容。",
                    mon_ids or evidence_ids,
                    layer="monitor",
                    scores={"s": 0.2, "c": 0.3, "e": 0.0, "g": 0.0, "r": 0.0, "k": 1.0, "u": 0.0, "sigma": sigma},
                    stream="monitor",
                    scene=scene,
                    title="补充有效监测样本",
                )
            )

    if not actions or (judge_out.get("next_action") == "abstain" and not judge_out.get("sufficient") and not any(item["type"] != "do_not_act" for item in actions)):
        if not any(item["type"] == "do_not_act" for item in actions):
            actions.append(
                _action(
                    "do_not_act",
                    "证据不足，本轮不建议改写或发布。",
                    evidence_ids,
                    layer="none",
                    scores={"s": 0.0, "c": 0.0, "e": e, "g": 0.0, "r": 0.0, "k": 0.0, "u": 0.0, "sigma": sigma},
                    stream="monitor",
                    scene=scene,
                    title="证据不足，暂不行动",
                )
            )

    ranked = rank_actions(actions)
    for item in ranked:
        item["auto_publish"] = False
        item["policy"] = "never_modify_merchant_site"
        item["effect_claimed"] = False
        item["geo_uplift"] = None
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
    raw = w["s"] * s + w["c"] * c + w["e"] * e + w["g"] * g + w["r"] * r - w["k"] * k + w["u"] * u
    value = max(0.0, raw)
    item["score"] = round(value, 4)
    item["priority"] = int(round(min(100.0, value / 3.5 * 100)))
    item["score_breakdown"] = {"s": s, "c": c, "e": e, "g": g, "r": r, "k": k, "u": u, "S": item["score"], "raw": round(raw, 4), "lambda": 0, "clamped": raw < 0}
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
                    other["score"] = round(max(0.0, float(other.get("score") or 0) * (1 - delta)), 4)
                    other["priority"] = int(round(min(100.0, float(other["score"]) / 3.5 * 100)))
    return ordered
