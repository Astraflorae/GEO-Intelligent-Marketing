"""OpenAI GPT stub. Uses configured API_BASE_URL/API_KEY/MODEL_NAME; default base is documented only."""

from app.llm.openai_compat import OpenAICompatibleModel

DEFAULT_BASE = "https://api.openai.com/v1"


class GptAdapter(OpenAICompatibleModel):
    provider = "openai"
