"""DashScope-native 通义千问. OpenAI compatible mode cannot return search_info/citations."""

from __future__ import annotations

import re
from ipaddress import ip_address
from urllib.parse import urlsplit

import httpx

from app.config import settings

CITE_RE = re.compile(r"\[(?:ref_)?(\d+)\]")

REGION_BASE = {
    "cn-beijing": "https://dashscope.aliyuncs.com/api/v1",
    "ap-southeast-1": "https://dashscope-intl.aliyuncs.com/api/v1",
}

SEARCH_FEE_CNY = {"turbo": 0.003, "max": 0.004, "agent": 0.0}


def dashscope_settings() -> dict[str, str]:
    region = settings.dashscope_region.strip() or "cn-beijing"
    explicit = settings.dashscope_base_url.strip().rstrip("/")
    base = explicit or REGION_BASE.get(region, REGION_BASE["cn-beijing"])
    strategy = (settings.dashscope_search_strategy.strip() or "turbo").lower()
    if strategy not in {"turbo", "max", "agent"}:
        strategy = "turbo"
    return {
        "api_key": settings.dashscope_api_key.strip(),
        "region": region,
        "base_url": base,
        "model": settings.dashscope_model.strip() or "qwen-plus",
        "search_strategy": strategy,
        "workspace": settings.dashscope_workspace.strip(),
    }


def key_configured() -> bool:
    return bool(dashscope_settings()["api_key"])


def generation_url(base_url: str) -> str:
    return f"{base_url.rstrip('/')}/services/aigc/text-generation/generation"


def mask_key(value: str) -> str:
    text = value.strip()
    if len(text) <= 8:
        return "********" if text else ""
    return f"{text[:4]}…{text[-4:]}"


def parse_search_info(body: dict) -> list[dict]:
    output = body.get("output") if isinstance(body.get("output"), dict) else {}
    info = output.get("search_info") if isinstance(output, dict) else None
    if not isinstance(info, dict):
        info = body.get("search_info") if isinstance(body.get("search_info"), dict) else {}
    rows = []
    for item in info.get("search_results") or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        rows.append(
            {
                "index": item.get("index"),
                "title": item.get("title") or "",
                "url": url,
                "site_name": item.get("site_name") or "",
            }
        )
    return rows


def parse_answer(body: dict) -> str:
    output = body.get("output") if isinstance(body.get("output"), dict) else {}
    choices = (output.get("choices") if isinstance(output, dict) else None) or body.get("choices") or []
    if not choices:
        return str((output or {}).get("text") or "")
    message = choices[0].get("message") or {}
    return str(message.get("content") or "")


def parse_usage(body: dict) -> tuple[int | None, int | None, int | None]:
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    prompt = usage.get("input_tokens", usage.get("prompt_tokens"))
    completion = usage.get("output_tokens", usage.get("completion_tokens"))
    plugins = usage.get("plugins") if isinstance(usage.get("plugins"), dict) else {}
    search = plugins.get("search") if isinstance(plugins.get("search"), dict) else {}
    count = search.get("count")
    return (
        int(prompt) if prompt is not None else None,
        int(completion) if completion is not None else None,
        int(count) if count is not None else None,
    )


def cited_from_answer(answer: str, sources: list[dict]) -> list[str]:
    by_index: dict[int, set[str]] = {}
    for item in sources:
        if not isinstance(item, dict):
            continue
        index = str(item.get("index"))
        if re.fullmatch(r"[0-9]{1,10}", index):
            by_index.setdefault(int(index), set()).add(str(item.get("url") or ""))
    urls: list[str] = []
    for match in CITE_RE.finditer(answer or ""):
        if len(match[1]) > 10:
            continue
        choices = by_index.get(int(match[1]), set())
        if len(choices) != 1:
            continue
        url = next(iter(choices))
        if citation_host(url) and url not in urls:
            urls.append(url)
    return urls


def search_executed(sources: list[dict], intent_count: int | None) -> bool:
    # plugins.search.count is intent, not proof of retrieval. Sources are proof.
    return bool(sources)


def estimate_search_fee(strategy: str, enable_search: bool) -> float:
    if not enable_search:
        return 0.0
    return SEARCH_FEE_CNY.get(strategy, SEARCH_FEE_CNY["turbo"])


def citation_host(url: str) -> str:
    """Return a canonical HTTP(S) host without trusting path/query, credentials or aliases."""
    if (not isinstance(url, str) or not url or len(url) > 4096
            or re.search(r"[\s\\\x00-\x1f\x7f]", url)):
        return ""
    try:
        parsed = urlsplit(url)
        if (parsed.scheme not in {"http", "https"} or parsed.username is not None
                or not parsed.hostname or parsed.port == 0 or parsed.netloc.endswith(":")):
            return ""
        host = parsed.hostname.removesuffix(".")
        if "%" in host:
            return ""
        if ":" in host or re.fullmatch(r"[\d.]+", host):
            return str(ip_address(host))
        host = host.encode("idna").decode("ascii").lower()
        if len(host) > 253 or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                                  for label in host.split(".")):
            return ""
        return host.removeprefix("www.")
    except ValueError:
        return ""


def official_host(merchant_site: str) -> str:
    site = (merchant_site or "").strip()
    host = citation_host(site if "://" in site else "https://" + site)
    return host if "." in host or ":" in host else ""


def official_site_hit(cited_urls: list[str], merchant_site: str, aliases: list[str]) -> bool:
    """Aliases are accepted for call compatibility only. A domain hit is not claim support."""
    host = official_host(merchant_site)
    if not host:
        return False
    subdomains = not re.fullmatch(r"[\d.]+", host)
    return any(other == host or (subdomains and other.endswith("." + host))
               for other in map(citation_host, cited_urls))


def post_generation(*, enable_search: bool, prompt: str, live: bool) -> httpx.Response:
    cfg = dashscope_settings()
    if not cfg["api_key"]:
        raise RuntimeError("未配置 DASHSCOPE_API_KEY。")
    if not live:
        raise RuntimeError("未发起 live 请求。")
    headers = {
        "Authorization": f"Bearer {cfg['api_key']}",
        "Content-Type": "application/json",
    }
    if cfg["workspace"]:
        headers["X-DashScope-WorkSpace"] = cfg["workspace"]
    parameters: dict = {"result_format": "message"}
    if enable_search:
        parameters["enable_search"] = True
        parameters["search_options"] = {
            "enable_source": True,
            "enable_citation": True,
            "citation_format": "[]",
            "search_strategy": cfg["search_strategy"],
            "forced_search": True,
        }
    payload = {
        "model": cfg["model"],
        "input": {"messages": [{"role": "user", "content": prompt}]},
        "parameters": parameters,
    }
    return httpx.post(
        generation_url(cfg["base_url"]),
        headers=headers,
        json=payload,
        timeout=settings.llm_timeout_seconds,
        trust_env=False,
    )
