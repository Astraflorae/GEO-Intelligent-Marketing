"""Structured actions with an evidence contract. Never publishes merchant sites."""

from __future__ import annotations

from typing import Any

from app.degeo.labels import ACTION_COST, ACTION_FAMILY, ACTION_TYPES, ABC_LABEL, GROUP_LABEL, N_MIN_MONITOR, TASK_ABC, TECH_ACTION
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
    check_key: str = "",
    target_url: str | None = None,
) -> dict[str, Any]:
    if action_type not in ACTION_TYPES:
        action_type = "do_not_act"
    abc = TASK_ABC.get(action_type, "C")
    group = "investigate"
    if stream == "tech" or ACTION_FAMILY.get(action_type) == "tech":
        group = "technology"
    elif abc == "A":
        group = "site_content"
    elif abc == "B":
        group = "internal_kb"
    if not _evidence_ok(evidence_ids) and action_type not in {"do_not_act", "investigate", "add_monitor_sample"}:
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
            "group": "investigate",
            "group_label": GROUP_LABEL["investigate"],
            "target_url": None,
            "content_instructions": "",
            "evidence_refs": [],
            "objective": "",
            "acceptance_criteria": "",
            "check_key": "",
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
        "group": group,
        "group_label": GROUP_LABEL.get(group, group),
        "target_url": target_url,
        "content_instructions": "",
        "evidence_refs": list(evidence_ids),
        "objective": "",
        "acceptance_criteria": "",
        "check_key": check_key,
    }


def monitor_sample_scopes(exposure: dict[str, Any]) -> list[dict[str, Any]]:
    """Job-scoped sample gaps. Not per consumer scene. Distinct unconfigured platform sets stay distinct."""
    valid_n = int(exposure.get("valid_n") or 0)
    batch = str(exposure.get("batch_id") or "all")
    unconf = sorted({str(item) for item in (exposure.get("unconfigured_platforms") or []) if item})
    scopes: list[dict[str, Any]] = []
    if unconf:
        joined = "、".join(unconf)
        scopes.append(
            {
                "slot": f"unconfigured:{','.join(unconf)}|{batch}",
                "kind": "unconfigured",
                "platforms": unconf,
                "claim": f"监测平台未配置：{joined}。动作是补配置/补测，不是「品牌未被推荐」，也不是改内容。",
            }
        )
    if valid_n == 0 and not unconf:
        scopes.append(
            {
                "slot": f"no_valid|{batch}",
                "kind": "no_valid",
                "platforms": [],
                "claim": "监测 succeeded 样本不足。动作是补测/配置，不是「品牌未被推荐」，也不是改内容。",
            }
        )
    elif 0 < valid_n < N_MIN_MONITOR:
        scopes.append(
            {
                "slot": f"below_n_min|{batch}",
                "kind": "below_n_min",
                "platforms": [],
                "claim": f"有效监测样本 {valid_n} 条，低于最少 {N_MIN_MONITOR} 条。动作是补测，不是「品牌未被推荐」，也不是改内容。",
            }
        )
    return scopes


def _grounded_url(dual: dict[str, Any]) -> str | None:
    doc = dual.get("site_doc") or {}
    if not isinstance(doc, dict):
        return None
    url = str(doc.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return None
    if doc.get("source_class") not in {"official_site", "same_brand_host"} and doc.get("table") != "page_passages":
        return None
    return url


def _attach_site_content(item: dict[str, Any], dual: dict[str, Any], question: str) -> dict[str, Any]:
    if item.get("group") != "site_content":
        if item.get("group") == "internal_kb":
            item["claim"] = f"{item.get('claim') or ''} 这是系统知识库修复，用于让内部条目可核对，不是曝光提升方案。".strip()
            item["objective"] = "补齐或核对内部知识条目，不把该任务当成曝光改善。"
            item["acceptance_criteria"] = "知识条目可回指到现有官网摘录；不得声称曝光已提升。"
        return item
    url = _grounded_url(dual)
    item["target_url"] = url
    item["content_instructions"] = (
        f"在已确认的官网页（{'该 URL' if url else '未定位到具体页，不要编造网址'}）人工补一句可核对、可引用的事实，回答「{question[:40]}」。系统不会改站。"
    )
    item["objective"] = "让已爬官网子集对该问句有可核对的消费者可引用事实。"
    item["acceptance_criteria"] = "人工发布后，该事实可在目标页（若有 URL）被摘录核对；未给 URL 时不得虚构页面。"
    return item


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
            if not key:
                key = {
                    "网站可访问性": "reachability",
                    "HTTPS": "https",
                    "robots.txt": "robots",
                    "AI 爬虫规则": "ai_crawlers",
                    "llms.txt": "llms",
                    "Sitemap": "sitemap",
                    "标题与描述": "meta",
                    "标题结构": "structure",
                    "Schema.org": "schema",
                    "内容可引用性": "citability",
                }.get(str(check.get("title") or ""), "")
            action_type = TECH_ACTION.get(key, "do_not_act")
            check_id = str(check.get("id") or "")
            check_ids = [f"diagnosis_checks:{check_id}"] if check_id else []
            text = check.get("suggestion") or tech_suggestion(key, check.get("status") or "")
            s = max(0.0, (int(check.get("max_score") or 0) - int(check.get("score") or 0)) / 100)
            tech_url = str(diagnosis.get("final_url") or diagnosis.get("requested_url") or "").strip() or None
            tech = _action(
                action_type,
                (text or f"技术项 {key} 需要人工处理。")
                + " 这是历史静态诊断项，不是监测样本证明的原因，也不能解释推荐率。",
                check_ids,
                layer="tech",
                scores={"s": s, "c": 0.2, "e": 0.0, "g": 0.0, "r": 0.0, "k": ACTION_COST.get(action_type, 1) / 3, "u": s * 0.2, "sigma": sigma},
                target_ids=[check_id] if check_id else [],
                stream="tech",
                scene="__tech__",
                title=f"官网技术：{check.get('title') or key}",
                check_key=key,
                target_url=tech_url,
            )
            tech["rationale_note"] = "按 (目标URL, 检查项) 去重，不按场景文案复制。证据指向 diagnosis.checks，不是双层摘录编号。"
            tech["claim_class"] = "technology"
            actions.append(tech)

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
    elif label == "extract_gap" and dual.get("sufficient_site"):
        target = []
        doc = dual.get("site_doc") or {}
        if isinstance(doc, dict) and doc.get("id"):
            target = [str(doc["id"])]
        kind = str(dual.get("site_kind") or judge_out.get("scene_kind") or "")
        actions.append(
            _action(
                "fix_extract",
                f"官网层已有可核对事实（类型 {kind or '未知'}），知识条目未覆盖。优先检查抽取与入库，而不是改监测文案。这是系统知识库修复，不是曝光提升。",
                evidence_ids,
                layer="kb",
                scores={"s": 0.3, "c": 0.8, "e": e, "g": g, "r": 0.2, "k": 2 / 3, "u": 0.24, "sigma": sigma},
                target_ids=target,
                stream="knowledge",
                scene=scene,
                title="把官网事实写入知识库",
            )
        )
    elif label == "retrieve_gap" and dual.get("sufficient_site") and dual.get("sufficient_kb"):
        actions.append(
            _action(
                "clarify_entity",
                "供给扫描已覆盖且事实可核对，检索未命中。可人工核对条目关键词，而不是假设生成引擎截断。这是系统知识库调查，不是曝光提升。",
                evidence_ids,
                layer="kb",
                scores={"s": 0.2, "c": 0.5, "e": e, "g": g, "r": 0.1, "k": 2 / 3, "u": 0.1, "sigma": sigma},
                stream="knowledge",
                scene=scene,
                title="核对检索关键词",
            )
        )
    elif label in {"extract_gap", "retrieve_gap"}:
        reasons = []
        for key_name in ("site_doc", "kb_doc"):
            doc = dual.get(key_name) or {}
            if isinstance(doc, dict):
                reasons.extend(doc.get("reject_reasons") or [])
        why = "；".join(dict.fromkeys(reasons)) or "现有摘录不能支持该问句所需事实"
        actions.append(
            _action(
                "investigate",
                f"{why}。原 {label} 建议缺少直接支持，先调查问句与证据是否同类，不要写入知识库或改官网。",
                evidence_ids,
                layer="monitor",
                scores={"s": 0.15, "c": 0.4, "e": 0.0, "g": 0.0, "r": 0.0, "k": 1 / 3, "u": 0.1, "sigma": sigma},
                stream="monitor",
                scene=scene,
                title="证据不能支持该问句，先调查",
            )
        )
    elif label == "missing_site" and dual.get("sufficient_kb"):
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
                    "investigate",
                    "已爬子集未覆盖该问句，且知识库也没有可核对事实。先调查，不要编造页面或把主题相近段落写成可发布内容。",
                    evidence_ids,
                    layer="monitor",
                    scores={"s": 0.15, "c": 0.4, "e": 0.0, "g": 0.0, "r": 0.0, "k": 1 / 3, "u": 0.1, "sigma": sigma},
                    stream="monitor",
                    scene=scene,
                    title="缺少可核对事实，先调查",
                )
            )
    elif label == "missing_site":
        actions.append(
            _action(
                "investigate",
                "已爬子集未覆盖该问句所需事实。主题相近不是可发布内容，不要据此改官网。",
                evidence_ids,
                layer="monitor",
                scores={"s": 0.15, "c": 0.4, "e": 0.0, "g": 0.0, "r": 0.0, "k": 1 / 3, "u": 0.1, "sigma": sigma},
                stream="monitor",
                scene=scene,
                title="缺少可核对事实，先调查",
            )
        )
    elif verdict == "theme_only" or label == "insufficient":
        if scene == "口碑与评价" or str(judge_out.get("scene_kind") or dual.get("scene_kind") or "") == "reputation":
            region = str(dual.get("scene_region") or "")
            region_bit = f"并绑定「{region}」" if region else "（一般口碑同样需要消费者评价，不能只用简介）"
            reasons = []
            for key in ("site_doc", "kb_doc"):
                doc = dual.get(key) or {}
                if isinstance(doc, dict):
                    reasons.extend(doc.get("reject_reasons") or [])
            why = "；".join(dict.fromkeys(reasons)) or "现有摘录不是可解释的消费者口碑"
            actions.append(
                _action(
                    "investigate",
                    f"{why}。需要能解释的、与品牌{region_bit}相关的口碑证据。公司自评、荣誉或品牌名不够，不要据此改写官网。",
                    evidence_ids,
                    layer="monitor",
                    scores={"s": 0.15, "c": 0.4, "e": e, "g": 0.0, "r": 0.0, "k": 1 / 3, "u": 0.1, "sigma": sigma},
                    stream="monitor",
                    scene=scene,
                    title="口碑证据不足，需调查而非改写",
                )
            )
        else:
            reasons = []
            for key_name in ("site_doc", "kb_doc"):
                doc = dual.get(key_name) or {}
                if isinstance(doc, dict):
                    reasons.extend(doc.get("reject_reasons") or [])
            why = "；".join(dict.fromkeys(reasons)) or "只检索到主题相近内容，没有可核对事实"
            actions.append(
                _action(
                    "investigate",
                    f"{why}。本轮不建议改写官网或写入知识库。",
                    evidence_ids,
                    layer="monitor",
                    scores={"s": 0.15, "c": 0.4, "e": 0.0, "g": 0.0, "r": 0.0, "k": 1 / 3, "u": 0.1, "sigma": sigma},
                    stream="monitor",
                    scene=scene,
                    title="证据不足，需调查而非改写",
                )
            )

    mon_ids = list(exposure.get("evidence_ids") or [])
    for scope in monitor_sample_scopes(exposure):
        sample = _action(
            "add_monitor_sample",
            scope["claim"],
            mon_ids or evidence_ids,
            layer="monitor",
            scores={"s": 0.2, "c": 0.3, "e": 0.0, "g": 0.0, "r": 0.0, "k": 1.0, "u": 0.0, "sigma": sigma},
            stream="monitor",
            scene="监测样本",
            title="补充有效监测样本",
        )
        sample["monitor_scope"] = scope["slot"]
        sample["unconfigured_platforms"] = list(scope.get("platforms") or [])
        sample["claim_class"] = "monitor_sample"
        actions.append(sample)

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
    weak = verdict in {"theme_only", "insufficient"} or not judge_out.get("sufficient")
    cleaned: list[dict[str, Any]] = []
    for item in ranked:
        item["auto_publish"] = False
        item["policy"] = "never_modify_merchant_site"
        item["effect_claimed"] = False
        item["geo_uplift"] = None
        item["claim_class"] = item.get("claim_class") or dual.get("claim_class") or ""
        if weak and item.get("group") == "site_content":
            continue
        cleaned.append(_attach_site_content(item, dual, question))
    return cleaned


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
