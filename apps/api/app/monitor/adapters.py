"""Unified search adapters. Official HTTP APIs only. Unpaid paid-APIs stub."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from app.config import settings
from app.monitor.catalog import KIND_CONSUMER, KIND_PLAIN, KIND_WEB_API, PLATFORMS, PlatformSpec, platform_by_id
from app.monitor import ark as ark_mod
from app.monitor.dashscope import (
    cited_from_answer,
    dashscope_settings,
    estimate_search_fee,
    generation_url,
    key_configured,
    parse_answer,
    parse_search_info,
    parse_usage,
    search_executed,
)
from app.monitor.errors import official_code, request_id_of, user_message


@dataclass
class AdapterResult:
    status: str
    platform: str
    kind: str
    web_search: bool
    model: str = ""
    model_version: str = ""
    answer: str = ""
    citations: list[dict] = field(default_factory=list)
    search_sources: list[dict] = field(default_factory=list)
    cited_urls: list[str] = field(default_factory=list)
    search_requested: bool = False
    search_executed: bool = False
    search_call_count: int = 0
    request_params: dict = field(default_factory=dict)
    latency_ms: int = 0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cost_cny: float | None = None
    error: str = ""
    raw: dict = field(default_factory=dict)
    protocol: str = ""
    http_status: int | None = None
    error_code: str = ""
    request_id: str = ""


class SearchAdapter(Protocol):
    spec: PlatformSpec

    def search(self, prompt: str) -> AdapterResult: ...


def _env_value(names: tuple[str, ...]) -> str:
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    if "LLM_API_KEY" in names or "API_KEY" in names:
        return settings.llm_api_key.strip()
    return ""


def key_present(spec: PlatformSpec) -> bool:
    if spec.id == "deepseek-chat":
        return bool(_env_value(("DEEPSEEK_API_KEY", "LLM_API_KEY", "API_KEY")) or (settings.llm_configured and (settings.llm_provider or "deepseek") == "deepseek"))
    if spec.id in {"qwen-chat", "qwen-web-search"}:
        return key_configured()
    if spec.id in {"doubao-chat", "doubao-web-search"}:
        return ark_mod.key_configured()
    return bool(_env_value(spec.env_keys))


def _stub(spec: PlatformSpec, reason: str) -> AdapterResult:
    return AdapterResult(
        status="unconfigured",
        platform=spec.id,
        kind=spec.kind,
        web_search=spec.web_search,
        model="",
        error=reason,
        raw={"stub": True, "paid": spec.paid, "kind": spec.kind},
    )


def _usage(payload: dict) -> tuple[int | None, int | None]:
    usage = payload.get("usage") or {}
    prompt = usage.get("prompt_tokens")
    completion = usage.get("completion_tokens")
    return (int(prompt) if prompt is not None else None, int(completion) if completion is not None else None)


class StubAdapter:
    def __init__(self, spec: PlatformSpec, reason: str) -> None:
        self.spec = spec
        self.reason = reason

    def search(self, prompt: str) -> AdapterResult:
        result = _stub(self.spec, self.reason)
        result.raw["prompt_preview"] = prompt[:80]
        return result


class OpenAICompatAdapter:
    def __init__(self, spec: PlatformSpec, base_url: str, api_key: str, model: str, enable_search: bool = False) -> None:
        self.spec = spec
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.enable_search = enable_search

    def search(self, prompt: str) -> AdapterResult:
        started = time.perf_counter()
        payload: dict[str, object] = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
        }
        if self.enable_search:
            payload["enable_search"] = True
        try:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=settings.llm_timeout_seconds,
                trust_env=False,
            )
        except httpx.HTTPError as exc:
            return AdapterResult(
                status="failed",
                platform=self.spec.id,
                kind=self.spec.kind,
                web_search=self.spec.web_search,
                model=self.model,
                error=f"请求失败：{exc}",
                latency_ms=int((time.perf_counter() - started) * 1000),
                error_code="Timeout" if "timeout" in str(exc).lower() else "HTTPError",
            )
        latency = int((time.perf_counter() - started) * 1000)
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code >= 400:
            return AdapterResult(
                status="failed",
                platform=self.spec.id,
                kind=self.spec.kind,
                web_search=self.spec.web_search,
                model=self.model,
                error=user_message(code=official_code(body if isinstance(body, dict) else {}, body if isinstance(body, dict) else {}), http_status=response.status_code, vendor_message=str((body or {}).get("error") or f"HTTP {response.status_code}"), web_search=self.spec.web_search),
                latency_ms=latency,
                raw=body if isinstance(body, dict) else {},
                http_status=response.status_code,
                error_code=official_code(body if isinstance(body, dict) else {}, body if isinstance(body, dict) else {}),
                request_id=request_id_of(body if isinstance(body, dict) else {}, body if isinstance(body, dict) else {}),
            )
        choices = body.get("choices") or []
        message = (choices[0].get("message") or {}) if choices else {}
        answer = str(message.get("content") or "")
        citations = []
        for item in body.get("search_info", {}).get("search_results", []) if isinstance(body.get("search_info"), dict) else []:
            if isinstance(item, dict) and item.get("url"):
                citations.append({"url": item.get("url"), "title": item.get("title") or ""})
        prompt_tokens, completion_tokens = _usage(body)
        return AdapterResult(
            status="succeeded",
            platform=self.spec.id,
            kind=self.spec.kind,
            web_search=self.spec.web_search,
            model=self.model,
            answer=answer,
            citations=citations,
            latency_ms=latency,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            raw={"id": body.get("id"), "enable_search": self.enable_search},
        )


class OfficialJsonAdapter:
    """Generic POST JSON adapter for Tavily / Perplexity / OpenAI responses / Gemini."""

    def __init__(self, spec: PlatformSpec, url: str, headers: dict[str, str], payload_builder) -> None:
        self.spec = spec
        self.url = url
        self.headers = headers
        self.payload_builder = payload_builder

    def search(self, prompt: str) -> AdapterResult:
        started = time.perf_counter()
        try:
            response = httpx.post(
                self.url,
                headers=self.headers,
                json=self.payload_builder(prompt),
                timeout=settings.llm_timeout_seconds,
                trust_env=False,
            )
        except httpx.HTTPError as exc:
            return AdapterResult(
                status="failed",
                platform=self.spec.id,
                kind=self.spec.kind,
                web_search=self.spec.web_search,
                error=str(exc),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        latency = int((time.perf_counter() - started) * 1000)
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code >= 400:
            return AdapterResult(
                status="failed",
                platform=self.spec.id,
                kind=self.spec.kind,
                web_search=self.spec.web_search,
                error=user_message(code=official_code(body if isinstance(body, dict) else {}, body if isinstance(body, dict) else {}), http_status=response.status_code, vendor_message=str((body or {}).get("error") or f"HTTP {response.status_code}"), web_search=self.spec.web_search),
                latency_ms=latency,
                raw=body if isinstance(body, dict) else {},
                http_status=response.status_code,
                error_code=official_code(body if isinstance(body, dict) else {}, body if isinstance(body, dict) else {}),
                request_id=request_id_of(body if isinstance(body, dict) else {}, body if isinstance(body, dict) else {}),
            )
        answer, citations, model, prompt_tokens, completion_tokens = _parse_vendor(self.spec.id, body)
        return AdapterResult(
            status="succeeded",
            platform=self.spec.id,
            kind=self.spec.kind,
            web_search=self.spec.web_search,
            model=model,
            answer=answer,
            citations=citations,
            latency_ms=latency,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            raw={"keys": list(body)[:12] if isinstance(body, dict) else []},
        )


class DashScopeNativeAdapter:
    """Native text-generation endpoint. Required for search_info / sources / citations."""

    def __init__(self, spec: PlatformSpec, *, enable_search: bool) -> None:
        self.spec = spec
        self.enable_search = enable_search
        self.cfg = dashscope_settings()

    def search(self, prompt: str) -> AdapterResult:
        started = time.perf_counter()
        cfg = self.cfg
        headers = {
            "Authorization": f"Bearer {cfg['api_key']}",
            "Content-Type": "application/json",
        }
        if cfg["workspace"]:
            headers["X-DashScope-WorkSpace"] = cfg["workspace"]
        parameters: dict = {"result_format": "message"}
        if self.enable_search:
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
        params_meta = {
            "protocol": "dashscope-native",
            "region": cfg["region"],
            "base_url": cfg["base_url"],
            "model": cfg["model"],
            "enable_search": self.enable_search,
            "search_strategy": cfg["search_strategy"] if self.enable_search else None,
            "enable_source": True if self.enable_search else False,
            "enable_citation": True if self.enable_search else False,
            "forced_search": True if self.enable_search else False,
            "not_consumer_app": True,
            "not_openai_compatible": True,
        }
        try:
            response = httpx.post(
                generation_url(cfg["base_url"]),
                headers=headers,
                json=payload,
                timeout=settings.llm_timeout_seconds,
                trust_env=False,
            )
        except httpx.HTTPError as exc:
            return AdapterResult(
                status="failed",
                platform=self.spec.id,
                kind=self.spec.kind,
                web_search=self.spec.web_search,
                model=cfg["model"],
                search_requested=self.enable_search,
                request_params=params_meta,
                protocol="dashscope-native",
                error=user_message(code="", http_status=None, vendor_message=str(exc), web_search=self.enable_search),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        latency = int((time.perf_counter() - started) * 1000)
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        if response.status_code >= 400 or body.get("code"):
            code = official_code(body, body)
            req_id = request_id_of(body, body)
            return AdapterResult(
                status="failed",
                platform=self.spec.id,
                kind=self.spec.kind,
                web_search=self.spec.web_search,
                model=str(body.get("model") or cfg["model"]),
                search_requested=self.enable_search,
                request_params=params_meta,
                protocol="dashscope-native",
                error=user_message(
                    code=code,
                    http_status=response.status_code,
                    vendor_message=str(body.get("message") or ""),
                    web_search=self.enable_search,
                ),
                latency_ms=latency,
                http_status=response.status_code,
                error_code=code,
                request_id=req_id,
                raw={"code": code, "request_id": req_id, "http_status": response.status_code, "message": body.get("message")},
            )
        answer = parse_answer(body)
        sources = parse_search_info(body) if self.enable_search else []
        cited_urls = cited_from_answer(answer, sources)
        citations = [{"url": item["url"], "title": item.get("title") or "", "index": item.get("index")} for item in sources]
        prompt_tokens, completion_tokens, intent_count = parse_usage(body)
        executed = search_executed(sources, intent_count) if self.enable_search else False
        fee = estimate_search_fee(cfg["search_strategy"], self.enable_search and executed)
        search_calls = int(intent_count or 0) if self.enable_search and executed else 0
        model_version = str(body.get("model") or cfg["model"])
        return AdapterResult(
            status="succeeded",
            platform=self.spec.id,
            kind=self.spec.kind,
            web_search=self.spec.web_search,
            model=cfg["model"],
            model_version=model_version,
            answer=answer,
            citations=citations,
            search_sources=sources,
            cited_urls=cited_urls,
            search_requested=self.enable_search,
            search_executed=executed,
            search_call_count=search_calls,
            request_params={**params_meta, "search_intent_count": intent_count},
            latency_ms=latency,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_cny=round(fee, 6) if fee else None,
            protocol="dashscope-native",
            http_status=response.status_code,
            request_id=str(body.get("request_id") or ""),
            raw={
                "request_id": body.get("request_id"),
                "model": model_version,
                "search_info": (body.get("output") or {}).get("search_info") if isinstance(body.get("output"), dict) else None,
                "usage": body.get("usage"),
                "enable_search": self.enable_search,
                "search_executed": executed,
                "search_requested": self.enable_search,
                "not_consumer_qwen_app": True,
                "http_status": response.status_code,
            },
        )


class ArkResponsesAdapter:
    """Official Ark Responses API. Web search uses tools.type=web_search sources=[doubao]."""

    def __init__(self, spec: PlatformSpec, *, enable_search: bool) -> None:
        self.spec = spec
        self.enable_search = enable_search
        self.cfg = ark_mod.ark_settings()

    def search(self, prompt: str) -> AdapterResult:
        started = time.perf_counter()
        cfg = self.cfg
        payload = ark_mod.build_payload(prompt, enable_search=self.enable_search)
        params_meta = {
            "protocol": "ark-responses",
            "region": cfg["region"],
            "base_url": cfg["base_url"],
            "model": cfg["model"],
            "enable_search": self.enable_search,
            "tool": "web_search" if self.enable_search else None,
            "sources": ["doubao"] if self.enable_search else [],
            "reasoning_effort": cfg["reasoning_effort"],
            "not_consumer_app": True,
            "not_chat_as_search": True,
        }
        try:
            response = httpx.post(
                ark_mod.responses_url(cfg["base_url"]),
                headers={"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"},
                json=payload,
                timeout=settings.llm_timeout_seconds,
                trust_env=False,
            )
        except httpx.HTTPError as exc:
            return AdapterResult(
                status="failed",
                platform=self.spec.id,
                kind=self.spec.kind,
                web_search=self.spec.web_search,
                model=cfg["model"],
                search_requested=self.enable_search,
                request_params=params_meta,
                protocol="ark-responses",
                error=user_message(code="", http_status=None, vendor_message=str(exc), web_search=self.enable_search),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        latency = int((time.perf_counter() - started) * 1000)
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        code = ark_mod.official_code(body) or official_code(body, body)
        req_id = ark_mod.request_id_of(body) or request_id_of(body, body)
        if response.status_code >= 400 or body.get("error"):
            return AdapterResult(
                status="failed",
                platform=self.spec.id,
                kind=self.spec.kind,
                web_search=self.spec.web_search,
                model=str(body.get("model") or cfg["model"]),
                search_requested=self.enable_search,
                request_params=params_meta,
                protocol="ark-responses",
                error=user_message(
                    code=code,
                    http_status=response.status_code,
                    vendor_message=str((body.get("error") or {}).get("message") if isinstance(body.get("error"), dict) else body.get("message") or ""),
                    web_search=self.enable_search,
                ),
                latency_ms=latency,
                http_status=response.status_code,
                error_code=code,
                request_id=req_id,
                raw={"code": code, "request_id": req_id, "http_status": response.status_code, "error": body.get("error")},
            )
        answer = ark_mod.parse_answer(body)
        citations = ark_mod.parse_citations(body)
        sources = ark_mod.parse_search_sources(body)
        calls = ark_mod.parse_web_search_calls(body)
        prompt_tokens, completion_tokens, search_calls = ark_mod.parse_usage(body)
        executed = ark_mod.search_executed(calls=calls, sources=sources, search_call_count=search_calls) if self.enable_search else False
        if self.enable_search and executed and search_calls == 0:
            search_calls = max(1, len(calls))
        if not self.enable_search:
            search_calls = 0
        cited = ark_mod.cited_urls(citations)
        fee = ark_mod.estimate_search_fee(enable_search=self.enable_search, executed=executed, search_call_count=search_calls)
        model_version = str(body.get("model") or cfg["model"])
        return AdapterResult(
            status="succeeded",
            platform=self.spec.id,
            kind=self.spec.kind,
            web_search=self.spec.web_search,
            model=cfg["model"],
            model_version=model_version,
            answer=answer,
            citations=citations,
            search_sources=sources,
            cited_urls=cited,
            search_requested=self.enable_search,
            search_executed=executed,
            search_call_count=search_calls,
            request_params={**params_meta, "web_search_calls": calls, "tool_usage_web_search": search_calls},
            latency_ms=latency,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_cny=round(fee, 6) if fee else None,
            protocol="ark-responses",
            http_status=response.status_code,
            request_id=req_id,
            raw={
                "id": body.get("id"),
                "model": model_version,
                "usage": body.get("usage"),
                "output_types": [item.get("type") for item in (body.get("output") or []) if isinstance(item, dict)],
                "search_executed": executed,
                "search_requested": self.enable_search,
                "search_call_count": search_calls,
                "not_consumer_doubao_app": True,
                "http_status": response.status_code,
            },
        )


def _parse_vendor(platform_id: str, body: dict) -> tuple[str, list[dict], str, int | None, int | None]:
    if platform_id == "tavily-search":
        answer = str(body.get("answer") or "")
        citations = [{"url": item.get("url"), "title": item.get("title") or ""} for item in body.get("results") or [] if isinstance(item, dict)]
        return answer, citations, "tavily", None, None
    if platform_id == "perplexity-sonar":
        choices = body.get("choices") or []
        message = (choices[0].get("message") or {}) if choices else {}
        answer = str(message.get("content") or "")
        citations = [{"url": item} if isinstance(item, str) else item for item in body.get("citations") or []]
        prompt_tokens, completion_tokens = _usage(body)
        return answer, citations, str(body.get("model") or "sonar"), prompt_tokens, completion_tokens
    if platform_id == "openai-web-search":
        answer = str(body.get("output_text") or "")
        citations = []
        for item in body.get("output") or []:
            if not isinstance(item, dict):
                continue
            for content in item.get("content") or []:
                if isinstance(content, dict) and content.get("type") == "output_text":
                    answer = answer or str(content.get("text") or "")
        prompt_tokens, completion_tokens = _usage(body)
        return answer, citations, str(body.get("model") or ""), prompt_tokens, completion_tokens
    if platform_id == "gemini-grounding":
        candidates = body.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        answer = "".join(str(part.get("text") or "") for part in parts if isinstance(part, dict))
        citations = []
        grounding = (candidates[0].get("groundingMetadata") or {}) if candidates else {}
        for chunk in grounding.get("groundingChunks") or []:
            web = chunk.get("web") or {}
            if web.get("uri"):
                citations.append({"url": web.get("uri"), "title": web.get("title") or ""})
        return answer, citations, "gemini", None, None
    return "", [], "", None, None


def build_adapter(platform_id: str) -> SearchAdapter:
    spec = platform_by_id(platform_id)
    if spec is None:
        raise ValueError("未知平台")
    if spec.paid and not key_present(spec):
        return StubAdapter(spec, f"{spec.name} 为付费官方 API，尚未配置或未获批准。未发起请求，没有编造答案。")
    if not key_present(spec):
        return StubAdapter(spec, f"{spec.name} 未配置密钥。未发起请求，没有编造答案。")
    if spec.id == "deepseek-chat":
        key = _env_value(spec.env_keys) or settings.llm_api_key
        base = settings.llm_api_base_url.strip() or "https://api.deepseek.com"
        model = settings.llm_model_name.strip() or "deepseek-chat"
        return OpenAICompatAdapter(spec, base, key, model, enable_search=False)
    if spec.id == "qwen-chat":
        return DashScopeNativeAdapter(spec, enable_search=False)
    if spec.id == "qwen-web-search":
        return DashScopeNativeAdapter(spec, enable_search=True)
    if spec.id == "doubao-chat":
        return ArkResponsesAdapter(spec, enable_search=False)
    if spec.id == "doubao-web-search":
        return ArkResponsesAdapter(spec, enable_search=True)
    if spec.id == "openai-chat":
        key = _env_value(spec.env_keys)
        return OpenAICompatAdapter(spec, "https://api.openai.com/v1", key, "gpt-4o-mini", False)
    if spec.id == "openai-web-search":
        key = _env_value(spec.env_keys)
        return OfficialJsonAdapter(
            spec,
            "https://api.openai.com/v1/responses",
            {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            lambda prompt: {"model": "gpt-4o-mini", "tools": [{"type": "web_search"}], "input": prompt},
        )
    if spec.id == "perplexity-sonar":
        key = _env_value(spec.env_keys)
        return OfficialJsonAdapter(
            spec,
            "https://api.perplexity.ai/chat/completions",
            {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            lambda prompt: {"model": "sonar", "messages": [{"role": "user", "content": prompt}]},
        )
    if spec.id == "tavily-search":
        key = _env_value(spec.env_keys)
        return OfficialJsonAdapter(
            spec,
            "https://api.tavily.com/search",
            {"Content-Type": "application/json"},
            lambda prompt: {"api_key": key, "query": prompt, "include_answer": True},
        )
    if spec.id == "gemini-grounding":
        key = _env_value(spec.env_keys)
        return OfficialJsonAdapter(
            spec,
            f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={key}",
            {"Content-Type": "application/json"},
            lambda prompt: {
                "contents": [{"parts": [{"text": prompt}]}],
                "tools": [{"google_search": {}}],
            },
        )
    return StubAdapter(spec, "未实现的适配器。")


AVAIL_LABEL = {"connected": "已连接", "needs_config": "需配置", "unimplemented": "未实现"}
ROLE_LABEL = {"live": "监测队列", "offline_control": "离线对照", "none": "不可入队"}


def availability_of(spec: PlatformSpec) -> str:
    if not spec.implemented:
        return "unimplemented"
    if spec.live_eligible or spec.offline_control:
        if settings.monitor_fake_adapters:
            return "connected"
        return "connected" if key_present(spec) else "needs_config"
    return "unimplemented"


def queue_role_of(spec: PlatformSpec) -> str:
    if availability_of(spec) != "connected":
        return "none"
    if spec.live_eligible:
        return "live"
    if spec.offline_control:
        return "offline_control"
    return "none"


def describe_platforms(*, debug: bool = False) -> list[dict]:
    rows = []
    for spec in PLATFORMS:
        availability = availability_of(spec)
        role = queue_role_of(spec)
        row = {
            "id": spec.id,
            "name": spec.name,
            "kind": spec.kind,
            "kind_label": {
                KIND_PLAIN: "普通大模型（离线对照）",
                KIND_WEB_API: "官方联网 API",
                KIND_CONSUMER: "消费级 AI 搜索",
            }[spec.kind],
            "web_search": spec.web_search,
            "paid": spec.paid,
            "connected": availability == "connected",
            "stub": availability != "connected",
            "implemented": spec.implemented,
            "live_eligible": spec.live_eligible,
            "offline_control": spec.offline_control,
            "availability": availability,
            "availability_label": AVAIL_LABEL[availability],
            "queue_role": role,
            "queue_role_label": ROLE_LABEL[role],
            "note": spec.note,
            "same_model_control": spec.id in {"qwen-chat", "qwen-web-search", "doubao-chat", "doubao-web-search"},
            "protocol": (
                "dashscope-native"
                if spec.id in {"qwen-chat", "qwen-web-search"}
                else "ark-responses"
                if spec.id in {"doubao-chat", "doubao-web-search"}
                else ""
            ),
        }
        if debug:
            row["env_keys"] = list(spec.env_keys)
        rows.append(row)
    return rows


def admit_platforms(platform_ids: list[str], *, include_offline_control: bool) -> tuple[list[str], list[str], str | None]:
    live: list[str] = []
    control: list[str] = []
    for platform_id in platform_ids:
        spec = platform_by_id(platform_id)
        if spec is None:
            return [], [], "所选平台不在可配置名单中。"
        availability = availability_of(spec)
        if availability == "unimplemented":
            return [], [], f"「{spec.name}」未实现，不能进入监测队列。"
        if availability == "needs_config":
            return [], [], f"「{spec.name}」需配置官方密钥，未配置适配器不能进入监测队列。"
        role = queue_role_of(spec)
        if role == "live":
            live.append(platform_id)
        elif role == "offline_control":
            if not include_offline_control:
                return [], [], f"「{spec.name}」只作离线对照，不能当作联网监测。请改用已连接的官方搜索 API，或显式勾选离线对照。"
            control.append(platform_id)
        else:
            return [], [], f"「{spec.name}」不能进入监测队列。"
    if not live and not control:
        return [], [], "请选择已连接且可入队的平台。"
    if not live and include_offline_control and control:
        return [], control, None
    return live, control, None
