"""Vendor-decoupled language model facade."""

from __future__ import annotations

from app.config import settings
from app.llm.base import LanguageModel, ModelCallError
from app.llm.deepseek import DEFAULT_BASE as DEEPSEEK_BASE
from app.llm.deepseek import DeepSeekAdapter
from app.llm.openai import DEFAULT_BASE as OPENAI_BASE
from app.llm.openai import GptAdapter
from app.llm.qwen import QwenAdapter

PROVIDERS = {"deepseek", "qwen", "openai", "mock"}


def provider_name() -> str:
    raw = (settings.llm_provider or "").strip().lower()
    if raw:
        return raw if raw in PROVIDERS else ""
    if settings.llm_configured:
        return "deepseek"
    return ""


def current_model() -> LanguageModel | None:
    name = provider_name()
    if name == "mock":
        from app.llm.mock import MockModel

        return MockModel()
    if not settings.llm_configured or not name:
        return None
    base = settings.llm_api_base_url.strip()
    key = settings.llm_api_key.strip()
    model = settings.llm_model_name.strip()
    timeout = settings.llm_timeout_seconds
    max_tokens = settings.llm_max_output_tokens
    if name == "deepseek":
        adapter = DeepSeekAdapter(base or DEEPSEEK_BASE, key, model, timeout, max_tokens)
        adapter.provider = "deepseek"
        return adapter
    if name == "qwen":
        adapter = QwenAdapter(base, key, model, timeout, max_tokens)
        adapter.provider = "qwen"
        return adapter
    if name == "openai":
        adapter = GptAdapter(base or OPENAI_BASE, key, model, timeout, max_tokens)
        adapter.provider = "openai"
        return adapter
    return None


__all__ = ["LanguageModel", "ModelCallError", "current_model", "provider_name"]
