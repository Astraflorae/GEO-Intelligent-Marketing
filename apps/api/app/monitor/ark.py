"""Volcengine Ark Doubao. Responses API + official web_search tool only.

Not Chat Completions as-search. Not Doubao consumer App. Not unofficial/login bypass.
"""

from __future__ import annotations

from urllib.parse import urlparse

from app.config import settings

REGION_BASE = {
    "cn-beijing": "https://ark.cn-beijing.volces.com/api/v3",
}

# Pay-as-you-go Doubao Search Custom web search (official product billing).
SEARCH_FEE_CNY = 0.02
DEFAULT_MODEL = "doubao-seed-2-1-lite-260915"


def ark_settings() -> dict[str, str]:
    region = settings.ark_region.strip() or "cn-beijing"
    explicit = settings.ark_base_url.strip().rstrip("/")
    base = explicit or REGION_BASE.get(region, REGION_BASE["cn-beijing"])
    model = settings.ark_model.strip() or DEFAULT_MODEL
    effort = (settings.ark_reasoning_effort.strip() or "minimal").lower()
    if effort not in {"minimal", "low", "medium", "high"}:
        effort = "minimal"
    return {
        "api_key": settings.ark_api_key.strip(),
        "region": region,
        "base_url": base,
        "model": model,
        "reasoning_effort": effort,
    }


def key_configured() -> bool:
    return bool(ark_settings()["api_key"])


def responses_url(base_url: str) -> str:
    return f"{base_url.rstrip('/')}/responses"


def mask_key(value: str) -> str:
    text = value.strip()
    if len(text) <= 8:
        return "********" if text else ""
    return f"{text[:4]}…{text[-4:]}"


def web_search_tool() -> dict:
    return {"type": "web_search", "sources": ["doubao"]}


def build_payload(prompt: str, *, enable_search: bool) -> dict:
    cfg = ark_settings()
    payload: dict = {
        "model": cfg["model"],
        "stream": False,
        "input": [{"role": "user", "content": [{"type": "input_text", "text": prompt}]}],
        "reasoning": {"effort": cfg["reasoning_effort"]},
    }
    if enable_search:
        payload["tools"] = [web_search_tool()]
        payload["max_tool_calls"] = 3
    return payload


def _walk(obj, acc: list) -> None:
    if isinstance(obj, dict):
        acc.append(obj)
        for value in obj.values():
            _walk(value, acc)
    elif isinstance(obj, list):
        for item in obj:
            _walk(item, acc)


def parse_answer(body: dict) -> str:
    chunks: list[str] = []
    for item in body.get("output") or []:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "message":
            for content in item.get("content") or []:
                if isinstance(content, dict) and content.get("type") == "output_text":
                    text = str(content.get("text") or "")
                    if text:
                        chunks.append(text)
        elif item.get("type") == "output_text":
            text = str(item.get("text") or "")
            if text:
                chunks.append(text)
    if chunks:
        return "\n".join(chunks)
    return str(body.get("output_text") or "")


def parse_citations(body: dict) -> list[dict]:
    rows: list[dict] = []
    seen_set: set[str] = set()
    nodes: list = []
    _walk(body, nodes)
    for item in nodes:
        if item.get("type") != "url_citation":
            continue
        nested = item.get("url_citation") if isinstance(item.get("url_citation"), dict) else item
        url = str(nested.get("url") or "").strip()
        if not url or url in seen_set:
            continue
        seen_set.add(url)
        rows.append(
            {
                "title": nested.get("title") or "",
                "url": url,
                "site_name": nested.get("site_name") or "",
                "publish_time": nested.get("publish_time") or nested.get("page_age") or "",
                "summary": nested.get("summary") or "",
            }
        )
    return rows


def parse_search_sources(body: dict) -> list[dict]:
    rows: list[dict] = []
    seen: set[str] = set()
    nodes: list = []
    _walk(body, nodes)
    index = 1
    for item in nodes:
        kind = str(item.get("type") or "")
        if kind != "web_search_result":
            continue
        url = str(item.get("url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        rows.append(
            {
                "index": index,
                "title": item.get("title") or "",
                "url": url,
                "site_name": item.get("site_name") or urlparse(url).netloc,
            }
        )
        index += 1
    return rows


def parse_web_search_calls(body: dict) -> list[dict]:
    calls = []
    for item in body.get("output") or []:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "web_search_call":
            action = item.get("action") if isinstance(item.get("action"), dict) else {}
            calls.append(
                {
                    "id": item.get("id"),
                    "status": item.get("status"),
                    "query": action.get("query") or "",
                    "queries": action.get("queries") or [],
                }
            )
    nodes: list = []
    _walk(body, nodes)
    for item in nodes:
        if item.get("type") == "server_tool_use" and item.get("name") == "web_search":
            payload = item.get("input") if isinstance(item.get("input"), dict) else {}
            calls.append({"id": item.get("id"), "query": payload.get("query") or "", "queries": [payload.get("query")] if payload.get("query") else []})
    return calls


def parse_usage(body: dict) -> tuple[int | None, int | None, int]:
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    prompt = usage.get("input_tokens", usage.get("prompt_tokens"))
    completion = usage.get("output_tokens", usage.get("completion_tokens"))
    tool = usage.get("tool_usage") if isinstance(usage.get("tool_usage"), dict) else {}
    count = tool.get("web_search")
    if count is None:
        details = usage.get("tool_usage_details") if isinstance(usage.get("tool_usage_details"), dict) else {}
        web = details.get("web_search") if isinstance(details.get("web_search"), dict) else {}
        count = web.get("doubao")
    if count is None:
        server = usage.get("server_tool_use") if isinstance(usage.get("server_tool_use"), dict) else {}
        count = server.get("web_search_requests")
    return (
        int(prompt) if prompt is not None else None,
        int(completion) if completion is not None else None,
        int(count or 0),
    )


def cited_urls(citations: list[dict]) -> list[str]:
    urls: list[str] = []
    for item in citations:
        url = str(item.get("url") or "").strip()
        if url and url not in urls:
            urls.append(url)
    return urls


def search_executed(*, calls: list[dict], sources: list[dict], search_call_count: int) -> bool:
    completed = any(str(item.get("status") or "") in {"completed", ""} and (item.get("query") or item.get("id")) for item in calls)
    return bool(sources) or bool(search_call_count) or completed


def estimate_search_fee(*, enable_search: bool, executed: bool, search_call_count: int) -> float:
    if not enable_search or not executed:
        return 0.0
    n = search_call_count if search_call_count > 0 else 1
    return round(SEARCH_FEE_CNY * n, 6)


def official_code(body: dict) -> str:
    err = body.get("error") if isinstance(body.get("error"), dict) else {}
    code = err.get("code") or body.get("code") or err.get("type") or ""
    return str(code)


def request_id_of(body: dict) -> str:
    return str(body.get("id") or body.get("request_id") or "")
