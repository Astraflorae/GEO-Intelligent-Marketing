"""DeepSeek via the existing OpenAI-compatible client."""

from app.llm.openai_compat import OpenAICompatibleModel

DEFAULT_BASE = "https://api.deepseek.com"


class DeepSeekAdapter(OpenAICompatibleModel):
    provider = "deepseek"
