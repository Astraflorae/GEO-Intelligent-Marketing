"""Strict gap labels and action vocabulary for DE-GEO.

missing_site vs crawl_gap: a bounded crawl (MAX_PAGES=10) that returned pages is
not 'the whole site is missing'. crawl_gap is empty/failed/never-crawled supply.
Never invent generative-engine internal causes (truncation, authority bias, etc.).
"""

from __future__ import annotations

GAP_LABELS = (
    "missing_site",
    "crawl_gap",
    "extract_gap",
    "retrieve_gap",
    "insufficient",
    "unknown",
)

GAP_HELP = {
    "missing_site": "已爬到的官网段落/官方条目匹配分低于阈值。只描述已采集子集，不是整站不存在。",
    "crawl_gap": "尚未完成可用采集（无库、失败、或 pages_ok=0）。有限页数上限不等于整站缺失。",
    "extract_gap": "官网层已覆盖该意图，知识条目层未覆盖（抽取/入库缺口）。",
    "retrieve_gap": "供给扫描已覆盖，但混合检索未把证据排到阈值以上。",
    "insufficient": "证据不足以建议动作或不足以回答该意图。",
    "unknown": "无供给缺口或现有工具无法判定。两层均过阈值且事实成立时不是「无法判定」，而是已覆盖。禁止编造生成引擎内部失败原因。",
}

VERDICTS = ("covered", "theme_only", "missing_site", "crawl_gap", "extract_gap", "retrieve_gap", "insufficient", "unknown")

MERCHANT_VERDICT = {
    "covered": "该场景已有官网与知识库证据",
    "theme_only": "只检索到主题相近段落，尚未找到可核对的事实",
    "missing_site": "已爬官网子集未覆盖该事实",
    "crawl_gap": "暂无可用证据",
    "extract_gap": "官网已有可核对事实，知识库尚未收录",
    "retrieve_gap": "库里能扫到，检索没有排上来",
    "insufficient": "现有摘录还不够支持该事实",
    "unknown": "现有证据还不能判定",
    "no_evidence": "暂无可用证据",
}

TASK_ABC = {
    "publish_on_site": "A",
    "add_citability_block": "A",
    "add_schema": "A",
    "fix_meta": "A",
    "fix_structure": "A",
    "add_llms_txt": "A",
    "add_sitemap": "A",
    "add_robots": "A",
    "allow_ai_crawlers": "A",
    "add_https": "A",
    "fix_reachability": "A",
    "recrawl": "B",
    "fix_extract": "B",
    "clarify_entity": "B",
    "add_monitor_sample": "C",
    "investigate": "C",
    "do_not_act": "C",
}

TASK_STATUS = ("pending", "in_progress", "done", "skipped")
TASK_STATUS_LABEL = {"pending": "待处理", "in_progress": "处理中", "done": "已处理", "skipped": "暂不执行"}
ABC_LABEL = {"A": "官网优化", "B": "系统知识库修复", "C": "进一步调查"}
GROUP_LABEL = {
    "technology": "官网技术",
    "site_content": "官网内容",
    "internal_kb": "系统知识库（调查用，不是曝光提升）",
    "investigate": "进一步调查",
}
JOB_STATUS_LABEL = {
    "queued": "排队中",
    "running": "分析中",
    "cancelling": "取消中",
    "cancelled": "已取消",
    "completed": "已完成",
    "failed": "失败",
}
REPORT_SCHEMA = "jianyin-merchant-report-v2"

S2G_CATEGORIES = ("attribute", "evidence_span", "entity", "relation", "other")

NEXT_ACTIONS = ("retrieve", "diagnose", "act", "abstain")

ACTION_TYPES = (
    "fix_reachability",
    "add_https",
    "add_robots",
    "allow_ai_crawlers",
    "add_llms_txt",
    "add_sitemap",
    "fix_meta",
    "fix_structure",
    "add_schema",
    "add_citability_block",
    "recrawl",
    "fix_extract",
    "publish_on_site",
    "clarify_entity",
    "add_monitor_sample",
    "investigate",
    "do_not_act",
)

TECH_ACTION = {
    "reachability": "fix_reachability",
    "https": "add_https",
    "robots": "add_robots",
    "ai_crawlers": "allow_ai_crawlers",
    "llms": "add_llms_txt",
    "sitemap": "add_sitemap",
    "meta": "fix_meta",
    "structure": "fix_structure",
    "schema": "add_schema",
    "citability": "add_citability_block",
}

ACTION_FAMILY = {
    "fix_reachability": "tech",
    "add_https": "tech",
    "add_robots": "tech",
    "allow_ai_crawlers": "tech",
    "add_llms_txt": "tech",
    "add_sitemap": "tech",
    "fix_meta": "tech",
    "fix_structure": "tech",
    "add_schema": "tech",
    "add_citability_block": "content",
    "recrawl": "collect",
    "fix_extract": "collect",
    "publish_on_site": "content",
    "clarify_entity": "kb",
    "add_monitor_sample": "monitor",
    "investigate": "monitor",
    "do_not_act": "none",
}

ACTION_COST = {
    "fix_reachability": 2,
    "add_https": 1,
    "add_robots": 1,
    "allow_ai_crawlers": 1,
    "add_llms_txt": 1,
    "add_sitemap": 1,
    "fix_meta": 1,
    "fix_structure": 1,
    "add_schema": 1,
    "add_citability_block": 2,
    "recrawl": 2,
    "fix_extract": 2,
    "publish_on_site": 2,
    "clarify_entity": 2,
    "add_monitor_sample": 3,
    "investigate": 1,
    "do_not_act": 0,
}

PUBLISH_ACTIONS = frozenset()  # none: V8 never writes merchant websites

GE_INTERNAL_CAUSES = frozenset(
    {
        "context_truncation",
        "authority_bias",
        "s4_systemic_exclusion",
        "generator_hallucination_cause",
        "lost_in_the_middle",
    }
)

TAU_SITE = 0.25
TAU_KB = 0.25
TAU_RETRIEVE = 0.25
MAX_GAP_RETRIEVE = 2
MAX_TOOL_STEPS = 16
MAX_EVIDENCE = 8
MAX_QUESTIONS = 12
MAX_JOB_QUESTIONS = 40
MAX_CONCURRENT_QUESTIONS = 4
N_MIN_MONITOR = 3
METHOD_DEGEO = "degeo"
BASELINE_METHODS = ("dk_gap", "keyword", "bge", "single_layer", "agentgeo_baseline")


def is_gap_label(value: str) -> bool:
    return value in GAP_LABELS
