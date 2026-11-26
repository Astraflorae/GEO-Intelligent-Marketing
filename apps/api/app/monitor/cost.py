"""Rough CNY estimates from tokens plus DashScope search strategy fees. Not a billing invoice."""

from __future__ import annotations

from collections.abc import Iterable

from app.config import settings
from app.monitor.ark import SEARCH_FEE_CNY as ARK_SEARCH_FEE
from app.monitor.dashscope import SEARCH_FEE_CNY, dashscope_settings

# per 1k prompt / completion tokens, CNY, public list prices rounded
RATES = {
    "deepseek-chat": (0.001, 0.002),
    "openai-chat": (0.015, 0.06),
    "openai-web-search": (0.015, 0.06),
    "qwen-chat": (0.0008, 0.002),
    "qwen-web-search": (0.0008, 0.002),
    "doubao-chat": (0.0008, 0.0027),
    "doubao-web-search": (0.0008, 0.0027),
    "perplexity-sonar": (0.007, 0.028),
    "tavily-search": (0.05, 0.0),
    "gemini-grounding": (0.0007, 0.002),
}

ASSUMED_PROMPT = 120
ASSUMED_COMPLETION = 400
ASSUMED_WEB_PROMPT = 1800


def _pair(platform: str) -> tuple[float, float]:
    return RATES.get(platform, (0.01, 0.03))


def estimate_runs(platforms: list[str], question_count: int) -> dict:
    n = max(0, question_count) * len(platforms)
    cny = 0.0
    search_calls = 0
    doubao_search_calls = 0
    strategy = dashscope_settings()["search_strategy"]
    for platform in platforms:
        prompt_rate, completion_rate = _pair(platform)
        prompt = ASSUMED_WEB_PROMPT if platform in {"qwen-web-search", "doubao-web-search"} else ASSUMED_PROMPT
        cny += question_count * (prompt / 1000 * prompt_rate + ASSUMED_COMPLETION / 1000 * completion_rate)
        if platform == "qwen-web-search":
            search_calls += question_count
            cny += question_count * SEARCH_FEE_CNY.get(strategy, SEARCH_FEE_CNY["turbo"])
        if platform == "doubao-web-search":
            doubao_search_calls += question_count
            cny += question_count * ARK_SEARCH_FEE
    return {
        "runs": n,
        "assumed_prompt_tokens": ASSUMED_PROMPT,
        "assumed_web_prompt_tokens": ASSUMED_WEB_PROMPT,
        "assumed_completion_tokens": ASSUMED_COMPLETION,
        "qwen_search_calls": search_calls,
        "qwen_search_strategy": strategy if search_calls else None,
        "doubao_search_calls": doubao_search_calls,
        "estimated_cny": round(cny, 4),
        "budget_cny": settings.monitor_budget_cny,
        "max_runs": settings.monitor_max_runs_per_batch,
        "note": "预估，不是账单。DashScope turbo 约 0.003 元/次；豆包搜索 Custom 按量约 0.02 元/次，另加模型 token。",
    }


def actual_cost(runs: Iterable[dict]) -> dict:
    prompt = 0
    completion = 0
    cny = 0.0
    count = 0
    for row in runs:
        count += 1
        p = int(row.get("prompt_tokens") or 0)
        c = int(row.get("completion_tokens") or 0)
        prompt += p
        completion += c
        prompt_rate, completion_rate = _pair(str(row.get("platform") or ""))
        cny += p / 1000 * prompt_rate + c / 1000 * completion_rate
        if row.get("cost_cny") is not None:
            cny += float(row["cost_cny"])
        elif row.get("platform") == "qwen-web-search" and row.get("search_executed"):
            cny += SEARCH_FEE_CNY.get(str(row.get("search_strategy") or "turbo"), SEARCH_FEE_CNY["turbo"])
        elif row.get("platform") == "doubao-web-search" and row.get("search_executed") and row.get("cost_cny") is None:
            n = int(row.get("search_call_count") or 1)
            cny += ARK_SEARCH_FEE * max(1, n)
    return {
        "runs": count,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "estimated_cny": round(cny, 4),
        "note": "按实际 token 粗算，含已执行的官方搜索次数费。未返回用量则为 0。",
    }
