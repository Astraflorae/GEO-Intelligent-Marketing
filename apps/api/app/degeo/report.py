"""Merchant-grade GEO report. Twelve sections. No fake GEO uplift."""

from __future__ import annotations

from typing import Any

from app.degeo import ENGINE_VERSION, PAPER_NOTE
from app.degeo.labels import ABC_LABEL, MERCHANT_VERDICT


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


def _platforms(visibility: dict[str, Any], excerpts: list[dict[str, Any]]) -> dict[str, Any]:
    platforms = visibility.get("platforms") or {}
    web = visibility.get("web") or {}
    offline = visibility.get("offline") or {}
    return {
        "note": "千问/豆包只统计已存 succeeded 联网样本。一侧 unconfigured 记未测，不是不推荐。DeepSeek 仍是离线对照。",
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


def _gaps(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for run in runs:
        dual = run.get("dual_evidence") or {}
        site = dual.get("site_doc") or {}
        kb = dual.get("kb_doc") or {}
        rows.append(
            {
                "scene": run.get("scene"),
                "question": run.get("question_text"),
                "verdict": run.get("verdict"),
                "headline": run.get("merchant_headline") or MERCHANT_VERDICT.get(str(run.get("verdict") or ""), ""),
                "label": (run.get("judge") or {}).get("label"),
                "match_site": dual.get("match_site_score"),
                "match_kb": dual.get("match_kb_score"),
                "fact_site": dual.get("fact_site"),
                "fact_kb": dual.get("fact_kb"),
                "site_excerpt": site.get("excerpt") if isinstance(site, dict) else "",
                "site_url": site.get("url") if isinstance(site, dict) else "",
                "site_kind": site.get("kind") if isinstance(site, dict) else "",
                "kb_excerpt": kb.get("excerpt") if isinstance(kb, dict) else "",
                "kb_url": kb.get("url") if isinstance(kb, dict) else "",
                "kb_kind": kb.get("kind") if isinstance(kb, dict) else "",
            }
        )
    return rows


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
    no_crawl = (crawl.get("status") or "never") in {"never", ""} or not (crawl.get("pages_ok") or knowledge.get("passages"))
    valid_n = int(visibility.get("valid_n") or 0)
    quality = {
        "available": bool(diagnosis.get("ok")) and not no_crawl,
        "score": diagnosis.get("score") if diagnosis.get("ok") and not no_crawl else None,
        "note": "暂无可用证据" if no_crawl else (diagnosis.get("disclaimer") or "诊断分不是推荐率。"),
    }
    grouped = {"A": [], "B": [], "C": []}
    for task in tasks:
        grouped.get(task.get("abc") or "C", grouped["C"]).append(task)
    unresolved = [
        run
        for run in runs
        if run.get("verdict") in {"insufficient", "unknown", "theme_only", "crawl_gap"} or run.get("status") == "failed"
    ]
    return {
        "engine_version": ENGINE_VERSION,
        "paper_note": PAPER_NOTE,
        "auto_publish": False,
        "live_api": False,
        "geo_uplift": None,
        "pipeline": pipeline,
        "tools_used": tools_used,
        "tools_conditional": True,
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
            "weak_scenes": _weak_scenes(runs),
            "competitor_observable": {
                "competitors": merchant.get("competitors") or [],
                "competitor_mention_rate": visibility.get("competitor_mention_rate") if valid_n else None,
                "competitor_recommend_rate": visibility.get("competitor_recommend_rate") if valid_n else None,
                "paired": {"ok": paired.get("ok"), "note": paired.get("note"), "paired_n": paired.get("paired_n")},
                "note": "只报告监测里能观察到的竞品差异，不编造销量。",
            },
            "site_coverage": {
                "pages_ok": crawl.get("pages_ok"),
                "status": crawl.get("status"),
                "bounded": True,
                "max_pages": crawl.get("max_pages"),
                "note": crawl.get("note") if not no_crawl else "暂无可用证据。尚未采集 ≠ 官网质量 0，也不是整站缺失。",
            },
            "kb_coverage": {
                "item_total": knowledge.get("item_total") or 0,
                "passages": knowledge.get("passages") or 0,
                "semantic_edges": 0,
            },
            "knowledge_gaps": _gaps(runs),
            "site_tech": {
                "ok": bool(diagnosis.get("ok")),
                "score": quality["score"],
                "rule_version": diagnosis.get("rule_version"),
                "checks": diagnosis.get("checks") or [],
                "weights_frozen": True,
                "separated": True,
                "note": "技术诊断与知识缺口分列。诊断 10 项只读，权重未改。",
            },
            "executable_tasks": grouped,
            "priorities": sorted(tasks, key=lambda item: int(item.get("priority") or 0), reverse=True)[:12],
            "unresolved": [
                {
                    "question": run.get("question_text"),
                    "scene": run.get("scene"),
                    "verdict": run.get("verdict"),
                    "headline": run.get("merchant_headline"),
                    "reason": ((run.get("judge") or {}).get("uncertainty") or {}).get("reason"),
                }
                for run in unresolved
            ],
        },
        "abc_label": ABC_LABEL,
        "task_n": len(tasks),
        "run_n": len(runs),
    }
