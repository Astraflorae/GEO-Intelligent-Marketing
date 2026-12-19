"""Structured actions with an evidence contract. Never publishes merchant sites."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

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
    if not _evidence_ok(evidence_ids) and action_type not in {"do_not_act", "investigate", "add_monitor_sample", "recrawl"}:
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
        "status": "fact" if _evidence_ok(evidence_ids) and abc != "C" else "insufficient",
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
        "human_only": abc == "A",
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
    pooled_n = int(exposure.get("pooled_valid_n") or 0)
    unlinked_n = int(exposure.get("unlinked_n") or max(0, pooled_n - valid_n))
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
                "claim": f"监测平台未配置：{joined}。先核对密钥与权限，不是「品牌未被推荐」，也不是改内容。未授权前不建议付费补测。",
            }
        )
    if unlinked_n > 0:
        scopes.append(
            {
                "slot": f"link_history|{batch}",
                "kind": "link_history",
                "platforms": [],
                "claim": (
                    f"本题窗口 valid_n={valid_n}，另有 {unlinked_n} 条同文 succeeded 历史样本尚未确认题 ID。"
                    "先按完整题文、商家与批次核对该批历史记录能否关联；同文候选不能写成原历史题 ID，不建议直接付费补测。"
                ),
            }
        )
    elif valid_n == 0 and not unconf:
        scopes.append(
            {
                "slot": f"no_valid|{batch}",
                "kind": "no_valid",
                "platforms": [],
                "claim": "尚无有效监测样本。请先核对设置与可关联历史记录，再决定是否补测。不代表品牌未被推荐，不建议直接付费。",
            }
        )
    elif 0 < valid_n < N_MIN_MONITOR:
        scopes.append(
            {
                "slot": f"below_n_min|{batch}",
                "kind": "below_n_min",
                "platforms": [],
                "claim": (
                    f"本题窗口有效监测样本 {valid_n} 条，低于最少 {N_MIN_MONITOR} 条。"
                    "先核对本题窗口与同文历史样本，不是「品牌未被推荐」，也不是改内容。未授权前不建议付费补测。"
                ),
            }
        )
    return scopes


def _diagnosed_url(value: str) -> str | None:
    try:
        url = urlsplit(value)
        if url.scheme in {"http", "https"} and url.hostname and not url.username and not url.password:
            return value
    except ValueError:
        return None
    return None


def _attach_contract(item: dict[str, Any], dual: dict[str, Any], question: str) -> dict[str, Any]:
    kind = item["type"]
    if kind == "do_not_act":
        return item
    if item["abc"] != "A":
        steps = {
            "fix_extract": ("知识库抽取与入库", "核对官网原文，检查分段、抽取和入库记录。", "条目与原文一致，可回指来源。"),
            "clarify_entity": ("系统检索", "核对条目的索引和同义词，用原问句重试。", "原问句能检索到对应知识条目。"),
            "recrawl": ("官网采集", "检查访问范围、授权与采集失败原因，再补采。", "采集记录中有可读正文和来源。"),
            "add_monitor_sample": (
                "监测配置",
                "先按完整题文核对可关联的历史 succeeded 样本与题目编号。同文候选不能自动当作原历史题 ID。未授权前不建议付费补测。",
                "记录已核历史样本、未关联原因，以及是否仍缺本题窗口样本。",
            ),
            "investigate": ("事实核查", "核实来源、时间及适用范围，补充可追溯材料。", "记录核实依据；仍有分歧时继续标记待核实。"),
        }
        target, instructions, acceptance = steps[kind]
        item.update(target=target, content_instructions=instructions, acceptance_criteria=acceptance,
                    objective=item["title"] + ("；仅改善系统内部数据，不代表曝光提升。" if item["abc"] == "B" else ""))
        return item

    tech = item["group"] == "technology"
    doc = dual.get("kb_doc") or {}
    # A low-scoring, unrelated retrieved page is not a publication target.
    sources = item["evidence_ids"] if tech else [f"{doc['table']}:{doc['id']}"]
    facts = [item["check_fact"]] if tech else [doc["excerpt"]]
    region = {"meta": "页面标题与描述", "structure": "页面标题层级", "schema": "结构化数据"}.get(item["check_key"], "待定位")
    objective = "消除该技术检查项的问题" if tech else "让官网有可核对的事实回答消费者问题"
    instructions = item["claim"] if tech else f"人工确认目标页后补充「{question}」的事实说明，逐项核对原文。"
    acceptance = "人工复核同一页面和检查项，记录复测结果。" if tech else "复核页面事实、来源和适用范围与已确认条目一致。"
    item.update(target="官网技术检查项" if tech else "官网内容（页面待定位）",
                content_instructions=instructions, objective=objective, acceptance_criteria=acceptance)
    item["site_change"] = {
        "schema": "site-change-v1", "target_url": item["target_url"], "target_region": region,
        "change_type": kind, "suggested_content": instructions, "original_facts": facts,
        "evidence_sources": sources, "review_status": "历史诊断，待复核" if tech else "知识已确认，发布前需复核",
        "objective": objective, "implementation_conditions": "核实页面与资料时效、取得站点维护授权并人工审核。",
        "acceptance_criteria": acceptance, "auto_publish": False,
    }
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
    if judge_out.get("question_incomplete"):
        actions.append(
            _action(
                "investigate",
                "问句没有明确产品、服务或事实需求。请先完善问题，不要据此改官网或做知识抽取。",
                list(judge_out.get("evidence_ids") or []),
                layer="monitor",
                scores={"s": 0.0, "c": 0.2, "e": 0.0, "g": 0.0, "r": 0.0, "k": 1 / 3, "u": 0.1, "sigma": 1.0},
                stream="monitor",
                scene=str(judge_out.get("scene") or ""),
                title="完善监测问题后再分析",
            )
        )
        return actions
    label = str(judge_out.get("label") or "unknown")
    verdict = str(judge_out.get("verdict") or label)
    scene = str(judge_out.get("scene") or dual.get("scene") or "")
    evidence_ids = list(judge_out.get("evidence_ids") or [])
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
            tech_url = _diagnosed_url(str(diagnosis.get("final_url") or diagnosis.get("requested_url") or "").strip())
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
            tech["check_fact"] = f"{check.get('title') or key}：{'未通过' if check.get('status') == 'fail' else '需注意'}，{check.get('summary') or '见历史检查记录'}"
            actions.append(tech)

    if label == "crawl_gap":
        ids = list(crawl.get("evidence_ids") or evidence_ids)
        recrawl_abc_type = "recrawl"
        claim = "尚未采集到可用官网正文。请在授权范围内采集；这不是官网质量为 0，也不是整站不存在。"
        actions.append(
            _action(
                recrawl_abc_type,
                claim,
                ids or evidence_ids,
                layer="site",
                scores={"s": 0.4, "c": 1.0, "e": e, "g": g, "r": 0.0, "k": 2 / 3, "u": 0.4, "sigma": sigma},
                stream="knowledge",
                scene=scene,
                title="采集可用官网正文",
            )
        )
    elif label == "extract_gap" and dual.get("sufficient_site"):
        target = []
        doc = dual.get("site_doc") or {}
        if isinstance(doc, dict) and doc.get("id"):
            target = [str(doc["id"])]
        if dual.get("site_docs"):
            target = [str(row["id"]) for row in dual["site_docs"]]
        actions.append(
            _action(
                "fix_extract",
                f"官网有回答「{question}」的事实，知识库缺少可用条目。优先检查抽取与入库。这是系统知识库修复，不是曝光提升。",
                evidence_ids,
                layer="kb",
                scores={"s": 0.3, "c": 0.8, "e": e, "g": g, "r": 0.2, "k": 2 / 3, "u": 0.24, "sigma": sigma},
                target_ids=target,
                stream="knowledge",
                scene=scene,
                title="把官网事实写入知识库",
            )
        )
    elif label == "retrieve_gap" and dual.get("sufficient_kb"):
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
                f"{why}。先调查问句与证据是否同类，不要写入知识库或改官网。",
                evidence_ids,
                layer="monitor",
                scores={"s": 0.15, "c": 0.4, "e": 0.0, "g": 0.0, "r": 0.0, "k": 1 / 3, "u": 0.1, "sigma": sigma},
                stream="monitor",
                scene=scene,
                title="证据不能支持该问句，先调查",
            )
        )
    elif label == "missing_site" and dual.get("sufficient_kb"):
        kb_doc = dual.get("kb_doc") or {}
        # A single publication contract cannot safely represent a joint claim.
        if (not dual.get("requirements") and kb_doc.get("review_status") == "confirmed" and kb_doc.get("freshness_status") == "fresh"
                and kb_doc.get("source_class") in {"manual", "official_site", "same_brand_host"}
                and kb_doc.get("id") and kb_doc.get("table") and kb_doc.get("excerpt") and not kb_doc.get("reject_reasons")
                and kb_doc.get("supports_fact") and dual.get("fact_kb")
                and not dual.get("conflict") and not dual.get("duplicate_layers") and judge_out.get("sufficient")
                and dual.get("scene_kind") != "reputation"):
            actions.append(
                _action(
                    "publish_on_site",
                    f"知识库已有可引用内容，已采集官网子集未覆盖「{question}」。需先定位页面，系统不会改站。",
                    [kb_doc.get("evidence_id") or kb_doc["id"]],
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
                    "知识库有相关事实，但来源、时效、审核或适用范围仍需人工确认，暂不改站。",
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
            mon_ids,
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
                    "该问题已有支持事实，暂不改写。" if verdict == "covered" else "证据不足，本轮不建议改写或发布。",
                    evidence_ids,
                    layer="none",
                    scores={"s": 0.0, "c": 0.0, "e": e, "g": 0.0, "r": 0.0, "k": 0.0, "u": 0.0, "sigma": sigma},
                    stream="monitor",
                    scene=scene,
                    title="事实已覆盖，暂不行动" if verdict == "covered" else "证据不足，暂不行动",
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
        cleaned.append(_attach_contract(item, dual, question))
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
    item["score_breakdown"].update(formula="S=max(0,s+c+e+g+0.5*r-k+0.5*u); P=round(min(100,S/3.5*100))",
                                   weights=dict(w), base_priority=item["priority"], family_discounts=[])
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
                    other["score_breakdown"]["family_discounts"].append({"delta": delta, "score": other["score"], "priority": other["priority"]})
    return ordered
