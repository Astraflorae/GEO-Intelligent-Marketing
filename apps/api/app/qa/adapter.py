"""Compatibility re-export. New code should import from app.llm."""

from app.llm import current_model, provider_name
from app.llm.base import LanguageModel, ModelCallError
from app.llm.openai_compat import OpenAICompatibleModel

__all__ = ["LanguageModel", "ModelCallError", "OpenAICompatibleModel", "current_model", "provider_name"]
