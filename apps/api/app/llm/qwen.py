"""Qwen stub. DashScope compatible-mode URL is vendor-specific; this version never invents a production default or issues a live request unless the operator already set API_BASE_URL."""

from app.llm.openai_compat import OpenAICompatibleModel

# DashScope OpenAI-compatible mode is typically https://dashscope.aliyuncs.com/compatible-mode/v1
# Do not hard-code that as a live fallback in this version.


class QwenAdapter(OpenAICompatibleModel):
    provider = "qwen"
