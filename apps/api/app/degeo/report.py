"""Merchant-grade GEO report. Frozen snapshot. No fake GEO uplift."""

from __future__ import annotations

from typing import Any

from app.degeo import ENGINE_VERSION, PAPER_NOTE
from app.degeo.labels import ABC_LABEL, GROUP_LABEL, MERCHANT_VERDICT, REPORT_SCHEMA


PIPELINE = (
    "读取商家基础信息",
    "读取已有网站技术诊断结果",
    "读取官网采集状态及知识库数据",
    "读取该商家的真实 AI 监测报告",
    "分析千问、豆包等联网平台的实际回答与引用",
    "自动发现品牌提及不足、推荐不足、官网引用不足及竞品表现较强的场景",
    "对不同消费场景执行 DE-GEO 双层证据分析",
    "判断证据是否充分及具体缺失内容",
    "根据诊断结果选择对应工具及修复措施",
    "合并重复问题，生成完整的商家级 GEO 优化报告",
)

MERCHANT_ORDER = (
    "conclusions",
    "monitor_scope",
    "major_issues",
    "recommended_fixes",
    "unresolved",
    "next_step",
)


def _platforms(visibility: dict[str, Any], excerpts: list[dict[str, Any]]) -> dict[str, Any]:
    platforms = visibility.get("platforms") or {}
    web = visibility.get("web") or {}
    offline = visibility.get("offline") or {}
    return {
        "note": "联网平台成功样本与非联网对照分列，未配置不代表不推荐。",
        "web": {
            "valid_n": web.get("valid_n") if isinstance(web, dict) else visibility.get("valid_n"),
            "mention_rate": web.get("mention_rate") if isinstance(web, dict) else visibility.get("mention_rate"),
            "recommend_rate": web.get("recommend_rate") if isinstance(web, dict) else visibility.get("recommend_rate"),
            "official_cite_rate": web.get("official_cite_rate") if isinstance(web, dict) else visibility.get("official_cite_rate"),
            "visibility_score": web.get("visibility_score") if isinstance(web, dict) else visibility.get("visibility_score"),
        },
        "offline": offline if isinstance(offline, dict) else {},
        "by_platform": platforms,
        "excerpts": excerpts[:8],
        "live_api": False,
    }


def _weak_scenes(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    weak = []
    for run in runs:
        exposure = (run.get("diagnosis") or {}).get("exposure") or {}
        if exposure.get("valid_n", 0) <= 0:
            continue
        if exposure.get("observation") in {"not_mentioned", "mentioned_not_cited", "mentioned_not_recommended"}:
            weak.append(
                {
                    "scene": run.get("scene"),
                    "question": run.get("question_text"),
                    "observation": exposure.get("merchant_observation"),
                    "valid_n": exposure.get("valid_n"),
                    "mention_n": exposure.get("mention_n"),
                    "cite_n": exposure.get("cite_n"),
                    "recommend_n": exposure.get("recommend_n"),
                }
            )
    return weak


def _layer_evidence(
    excerpt: str,
    *,
    kind: str | None,
    url: str | None,
    reject: list[str],
    supports_fact: bool,
    sufficient: bool,
    retrieved: bool,
) -> dict[str, Any]:
    text = str(excerpt or "").strip()
    found = bool(retrieved or text or kind or url)
    if not found:
        return {
            "retrieved": False,
            "role": "empty",
            "excerpt": "",
            "kind": kind,
            "url": url or None,
            "reject": [],
            "supports_claim": False,
            "note": "这一层没有检索到正文。",
        }
    supports = bool(sufficient or (supports_fact and not reject))
    rejected = (not supports) or bool(reject)
    return {
        "retrieved": True,
        "role": "rejected" if rejected else "supports",
        "excerpt": text,
        "kind": kind,
        "url": url or None,
        "reject": list(dict.fromkeys(reject or [])),
        "supports_claim": not rejected,
        "note": (
            "已检索到正文，但未采纳为支持该结论的证据，不能当成口碑或所需事实。"
            if rejected
            else "该摘录用于支持当前判定。"
        ),
    }


def _gaps(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for run in runs:
        dual = run.get("dual_evidence") or {}
        site = dual.get("site_doc") or {}
        kb = dual.get("kb_doc") or {}
        layers = dual.get("evidence_layers") or {}
        rows.append(
            {
                "scene": run.get("scene"),
                "question": run.get("question_text"),
                "verdict": run.get("verdict"),
                "run_id": run.get("id"),
                "question_id": run.get("question_id"),
                "candidates": dual.get("candidates") or [],
                "candidate_total": dual.get("candidate_total"),
                "requirements": dual.get("requirements") or [],
                "missing_requirements": (run.get("judge") or {}).get("missing_requirements") or {},
                "scope_check": dual.get("scope_check"),
                "duplicate_layers": dual.get("duplicate_layers"),
                "independent_source_n": dual.get("independent_source_n"),
                "headline": run.get("merchant_headline") or MERCHANT_VERDICT.get(str(run.get("verdict") or ""), ""),
                "label": (run.get("judge") or {}).get("label"),
                "reason": ((run.get("judge") or {}).get("uncertainty") or {}).get("reason") or "",
                "match_site": dual.get("match_site_score"),
                "match_kb": dual.get("match_kb_score"),
                "fact_site": dual.get("fact_site"),
                "fact_kb": dual.get("fact_kb"),
                "related": layers.get("retrieved_or_related"),
                "supports_fact": layers.get("supports_required_facts"),
                "sufficient": layers.get("sufficient_to_answer"),
                "site_excerpt": site.get("excerpt") if isinstance(site, dict) else "",
                "site_url": site.get("url") if isinstance(site, dict) else "",
                "site_kind": site.get("kind") if isinstance(site, dict) else "",
                "site_reject": (site.get("reject_reasons") if isinstance(site, dict) else None) or [],
                "site_supports": bool(site.get("supports_fact") or site.get("sufficient")) if isinstance(site, dict) else False,
                "site_sufficient": bool(dual.get("sufficient_site", site.get("sufficient"))) if isinstance(site, dict) else False,
                "site_retrieved": bool(isinstance(site, dict) and (site.get("id") or site.get("excerpt") or site.get("kind"))),
                "kb_excerpt": kb.get("excerpt") if isinstance(kb, dict) else "",
                "kb_url": kb.get("url") if isinstance(kb, dict) else "",
                "kb_kind": kb.get("kind") if isinstance(kb, dict) else "",
                "kb_reject": (kb.get("reject_reasons") if isinstance(kb, dict) else None) or [],
                "kb_supports": bool(kb.get("supports_fact") or kb.get("sufficient")) if isinstance(kb, dict) else False,
                "kb_sufficient": bool(dual.get("sufficient_kb", kb.get("sufficient"))) if isinstance(kb, dict) else False,
                "kb_retrieved": bool(isinstance(kb, dict) and (kb.get("id") or kb.get("excerpt") or kb.get("kind"))),
            }
        )
    return rows


def _task_payload(task: dict[str, Any]) -> dict[str, Any]:
    extra = task.get("extra") or {}
    return {
        **task,
        "group": task.get("group") or extra.get("group") or "",
        "group_label": task.get("group_label") or extra.get("group_label") or "",
        "target_url": task.get("target_url") if "target_url" in task else extra.get("target_url"),
        "content_instructions": task.get("content_instructions") or extra.get("content_instructions") or "",
        "evidence_refs": task.get("evidence_refs") or extra.get("evidence_refs") or task.get("evidence") or [],
        "objective": task.get("objective") or extra.get("objective") or "",
        "acceptance_criteria": task.get("acceptance_criteria") or extra.get("acceptance_criteria") or "",
        "contributing_questions": extra.get("contributing_questions") or task.get("contributing_questions") or [],
        "contributing_scenes": extra.get("contributing_scenes") or task.get("contributing_scenes") or [],
        "unconfigured_platforms": extra.get("unconfigured_platforms") or task.get("unconfigured_platforms") or [],
        "monitor_scope": extra.get("monitor_scope") or task.get("monitor_scope") or "",
        "extra": extra or task.get("extra") or {},
        "geo_uplift": None,
        "effect_claimed": False,
    }


def _site_n(runs: list[dict[str, Any]]) -> int:
    best = 0
    for run in runs or []:
        dual = run.get("dual_evidence") or run.get("dual") or {}
        best = max(best, int(dual.get("site_n") or 0))
    return best


def site_coverage_state(
    crawl: dict[str, Any],
    knowledge: dict[str, Any] | None = None,
    runs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    knowledge = knowledge or {}
    pages_ok = int(crawl.get("pages_ok") or 0)
    passages = int(knowledge.get("passages") or 0)
    site_n = _site_n(runs or [])
    excerpt_n = max(pages_ok, passages, site_n)
    max_pages = crawl.get("max_pages")
    if excerpt_n > 0:
        return {
            "state": "subset",
            "no_crawl": False,
            "excerpt_n": excerpt_n,
            "line": f"已采集到官网摘录（{excerpt_n} 条），覆盖范围是已爬子集（最多 {max_pages or '有限'} 页），不是整站完成。",
            "note": crawl.get("note") or "已爬子集，不是整站。尚未采集到的路径不得写成整站缺失。",
        }
    status = str(crawl.get("status") or "never")
    if status in {"never", ""}:
        line = "暂无可用官网采集证据。尚未采集 ≠ 官网质量 0，也不是整站缺失。"
    else:
        line = "本次采集未得到可用官网正文。尚未采集到正文 ≠ 官网质量 0，也不是整站缺失。"
    return {
        "state": "none",
        "no_crawl": True,
        "excerpt_n": 0,
        "line": line,
        "note": "暂无可用证据。尚未采集 ≠ 官网质量 0，也不是整站缺失。",
    }


def _group_tasks(tasks: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {"technology": [], "site_content": [], "internal_kb": [], "investigate": []}
    for raw in tasks:
        task = _task_payload(raw)
        key = str(task.get("group") or "")
        if key not in grouped:
            if task.get("abc") == "A" and task.get("stream") == "tech":
                key = "technology"
            elif task.get("abc") == "A":
                key = "site_content"
            elif task.get("abc") == "B":
                key = "internal_kb"
            else:
                key = "investigate"
            task["group"] = key
            task["group_label"] = GROUP_LABEL.get(key, key)
        grouped[key].append(task)
    return grouped


def _conclusions(
    *,
    merchant: dict[str, Any],
    visibility: dict[str, Any],
    crawl: dict[str, Any],
    knowledge: dict[str, Any],
    runs: list[dict[str, Any]],
    tasks: list[dict[str, Any]],
    grouped: dict[str, list[dict[str, Any]]],
) -> list[str]:
    valid_n = int(visibility.get("valid_n") or 0)
    lines = [
        f"{merchant.get('name') or '该商家'}：分析 {len(runs)} 个问题，"
        f"{sum(1 for r in runs if (r.get('judge') or {}).get('sufficient'))} 个有可核对的事实，整理出 {len(tasks)} 项任务。",
        f"有效联网样本 {valid_n} 条。只分析已存数据，不自动改官网。" if valid_n else "暂无有效联网样本，不能判断品牌是否被推荐。",
    ]
    if visibility.get("unlinked_n"):
        lines.append(f"{visibility['unlinked_n']} 条有效联网记录没有题目编号，仅计入整体表现，不参与逐题判断。")
    coverage = site_coverage_state(crawl, knowledge, runs)
    lines.append(coverage["line"])
    rep = [run for run in runs if (run.get("scene") == "口碑与评价" or (run.get("judge") or {}).get("scene_kind") == "reputation")]
    weak_rep = [run for run in rep if run.get("verdict") in {"theme_only", "insufficient"}]
    if weak_rep:
        lines.append("口碑场景只有主题相近或公司自评/荣誉/品牌名，不能当成消费者口碑已经覆盖。")
    covered = [run for run in runs if run.get("verdict") == "covered"]
    if covered:
        lines.append(f"{len(covered)} 个场景在官网与知识库均有可核对事实，同源摘录不重复计数。")
    if grouped.get("internal_kb"):
        lines.append("系统知识库任务只用于核对内部条目，不是曝光提升方案。")
    if not tasks:
        lines.append("本轮没有可执行改写建议。弱证据不会编造官网内容任务。")
    return lines


def _major_issues(gaps: list[dict[str, Any]], weak: list[dict[str, Any]]) -> list[dict[str, Any]]:
    issues = []
    for gap in gaps:
        if gap.get("verdict") in {"covered"}:
            continue
        issues.append(
            {
                "question": gap.get("question"),
                "scene": gap.get("scene"),
                "verdict": gap.get("verdict"),
                "headline": gap.get("headline"),
                "reason": gap.get("reason"),
                "related": gap.get("related"),
                "supports_fact": gap.get("supports_fact"),
                "sufficient": gap.get("sufficient"),
                "evidence": {
                    "site": _layer_evidence(
                        str(gap.get("site_excerpt") or ""),
                        kind=gap.get("site_kind"),
                        url=gap.get("site_url"),
                        reject=list(gap.get("site_reject") or []),
                        supports_fact=bool(gap.get("site_supports")),
                        sufficient=bool(gap.get("site_sufficient")),
                        retrieved=bool(gap.get("site_retrieved")),
                    ),
                    "kb": _layer_evidence(
                        str(gap.get("kb_excerpt") or ""),
                        kind=gap.get("kb_kind"),
                        url=gap.get("kb_url"),
                        reject=list(gap.get("kb_reject") or []),
                        supports_fact=bool(gap.get("kb_supports")),
                        sufficient=bool(gap.get("kb_sufficient")),
                        retrieved=bool(gap.get("kb_retrieved")),
                    ),
                },
            }
        )
    for item in weak:
        issues.append(
            {
                "question": item.get("question"),
                "scene": item.get("scene"),
                "verdict": "monitor_weak",
                "headline": item.get("observation"),
                "reason": f"仅基于本题 {item['valid_n']} 条有效联网样本，未配置不代表未被推荐。",
                "related": None,
                "supports_fact": None,
                "sufficient": None,
                "evidence": {"site": {}, "kb": {}},
            }
        )
    return issues


def build_report(
    *,
    merchant: dict[str, Any],
    crawl: dict[str, Any],
    knowledge: dict[str, Any],
    diagnosis: dict[str, Any],
    visibility: dict[str, Any],
    paired: dict[str, Any],
    runs: list[dict[str, Any]],
    tasks: list[dict[str, Any]],
    excerpts: list[dict[str, Any]],
    pipeline: list[dict[str, Any]],
    tools_used: list[str],
) -> dict[str, Any]:
    coverage = site_coverage_state(crawl, knowledge, runs)
    no_crawl = bool(coverage["no_crawl"])
    valid_n = int(visibility.get("valid_n") or 0)
    quality = {
        "available": bool(diagnosis.get("ok")) and not no_crawl,
        "score": diagnosis.get("score") if diagnosis.get("ok") and not no_crawl else None,
        "note": coverage["note"] if no_crawl else (diagnosis.get("disclaimer") or "诊断分不是推荐率。"),
    }
    abc_grouped = {"A": [], "B": [], "C": []}
    frozen_tasks = [_task_payload(task) for task in tasks]
    for task in frozen_tasks:
        abc_grouped.get(task.get("abc") or "C", abc_grouped["C"]).append(task)
    stream_grouped = _group_tasks(frozen_tasks)
    unresolved = [
        run
        for run in runs
        if run.get("verdict") in {"insufficient", "unknown", "theme_only", "crawl_gap"} or run.get("status") == "failed"
    ]
    gaps = _gaps(runs)
    weak = _weak_scenes(runs)
    unresolved_rows = [
        {
            "question": run.get("question_text"),
            "scene": run.get("scene"),
            "verdict": run.get("verdict"),
            "headline": run.get("merchant_headline"),
            "reason": ((run.get("judge") or {}).get("uncertainty") or {}).get("reason"),
        }
        for run in unresolved
    ]
    merchant_view = {
        "schema": REPORT_SCHEMA,
        "policy_version": "facts-v2 · readiness-impact-v1",
        "next_step": (
            "请先核对监测批次与题库的关联，或在题库中准备消费者问题。" if not runs else
            "请先处理优先任务，再按验收条件核对结果。未决事实需补充来源，不能直接发布。" if frozen_tasks else
            "请核对证据与未决事项，必要时补充资料后重新分析。"
        ),
        "order": list(MERCHANT_ORDER),
        "conclusions": _conclusions(
            merchant=merchant, visibility=visibility, crawl=crawl, knowledge=knowledge, runs=runs, tasks=frozen_tasks, grouped=stream_grouped
        ),
        "monitor_scope": {
            "valid_n": valid_n,
            "unconfigured_n": visibility.get("unconfigured_n", (visibility.get("data_quality") or {}).get("unconfigured_n")),
            "segments": visibility.get("segments") or [],
            "platform_names": visibility.get("platform_names") or [],
            "unlinked_n": visibility.get("unlinked_n"),
            "search_requested_n": visibility.get("search_requested_n"),
            "mention_rate": visibility.get("mention_rate") if valid_n else None,
            "recommend_rate": visibility.get("recommend_rate") if valid_n else None,
            "official_cite_rate": visibility.get("official_cite_rate") if valid_n else None,
            "total": visibility.get("total"),
            "question_n": len(runs),
            "task_n": len(frozen_tasks),
            "visibility_score": visibility.get("visibility_score") if valid_n else None,
            "web_capable_succeeded_n": visibility.get("web_capable_succeeded_n"),
            "search_executed_n": visibility.get("search_executed_n"),
            "offline_succeeded_n": visibility.get("offline_succeeded_n"),
            "note": "有效样本只计联网平台调用成功的回答，并非每次都实际执行搜索。逐题仅计题目编号与题文均一致的样本。网站诊断分不能解释推荐率。",
            "platforms": _platforms(visibility, excerpts),
        },
        "major_issues": _major_issues(gaps, weak),
        "recommended_fixes": {
            "technology": stream_grouped["technology"],
            "site_content": stream_grouped["site_content"],
            "internal_kb": stream_grouped["internal_kb"],
            "investigate": stream_grouped["investigate"],
            "internal_kb_note": "系统知识库修复只用于内部条目可核对，不是曝光提升。",
            "site_content_note": "官网内容任务仅在有可核对事实缺口时给出。目标 URL 只写已定位到的页面，没有就不写。",
        },
        "unresolved": unresolved_rows,
        "group_label": GROUP_LABEL,
    }
    return {
        "engine_version": ENGINE_VERSION,
        "report_schema": REPORT_SCHEMA,
        "paper_note": PAPER_NOTE,
        "auto_publish": False,
        "live_api": False,
        "geo_uplift": None,
        "snapshot": True,
        "historic": True,
        "presentation_note": "这是当时保存的分析快照，不是重新跑的结果。",
        "pipeline": pipeline,
        "tools_used": tools_used,
        "tools_conditional": True,
        "merchant_view": merchant_view,
        "sections": {
            "geo_overview": {
                "merchant": {"id": merchant.get("id"), "name": merchant.get("name"), "site": merchant.get("site"), "industry": merchant.get("industry")},
                "headline": "商家级 GEO 分析。不是 AgentGEO 数字复现，也不会自动改官网。",
                "quality": quality,
                "visibility_score": visibility.get("visibility_score") if valid_n else None,
                "valid_n": valid_n,
            },
            "platform_monitor": _platforms(visibility, excerpts),
            "valid_n_scope": {
                "valid_n": valid_n,
                "unconfigured_n": visibility.get("unconfigured_n") or (visibility.get("data_quality") or {}).get("unconfigured_n"),
                "total": visibility.get("total"),
                "note": "valid_n 只计 succeeded。未配置 ≠ 未推荐。没有有效样本时可见性为空，不是 0。",
            },
            "weak_scenes": weak,
            "competitor_observable": {
                "competitors": merchant.get("competitors") or [],
                "competitor_mention_rate": visibility.get("competitor_mention_rate") if valid_n else None,
                "competitor_recommend_rate": visibility.get("competitor_recommend_rate") if valid_n else None,
                "paired": {"ok": paired.get("ok"), "note": paired.get("note"), "paired_n": paired.get("paired_n")},
                "note": "只报告监测里能观察到的竞品差异，不编造销量。",
            },
            "site_coverage": {
                "pages_ok": crawl.get("pages_ok"),
                "passages": knowledge.get("passages") or 0,
                "status": crawl.get("status"),
                "bounded": True,
                "max_pages": crawl.get("max_pages"),
                "state": coverage["state"],
                "note": coverage["note"],
            },
            "kb_coverage": {
                "item_total": knowledge.get("item_total") or 0,
                "passages": knowledge.get("passages") or 0,
                "semantic_edges": 0,
            },
            "knowledge_gaps": gaps,
            "site_tech": {
                "ok": bool(diagnosis.get("ok")),
                "score": quality["score"],
                "rule_version": diagnosis.get("rule_version"),
                "checks": diagnosis.get("checks") or [],
                "weights_frozen": True,
                "separated": True,
                "note": "技术诊断与知识缺口分列。诊断 10 项只读，权重未改。",
            },
            "executable_tasks": abc_grouped,
            "priorities": frozen_tasks[:12],
            "unresolved": unresolved_rows,
        },
        "abc_label": ABC_LABEL,
        "task_n": len(frozen_tasks),
        "run_n": len(runs),
    }
