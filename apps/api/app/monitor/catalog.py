"""Official adapter catalog. Consumer products are never faked with plain chat."""

from __future__ import annotations

from dataclasses import dataclass

KIND_PLAIN = "plain_llm"
KIND_WEB_API = "web_enabled_api"
KIND_CONSUMER = "consumer_ai_search"

KIND_LABELS = {
    KIND_PLAIN: "普通大模型聊天（无官方联网工具，不能当作 AI 搜索）",
    KIND_WEB_API: "供应商官方联网 / 检索 API",
    KIND_CONSUMER: "消费级 AI 搜索产品的官方 API",
}


@dataclass(frozen=True)
class PlatformSpec:
    id: str
    name: str
    kind: str
    web_search: bool
    env_keys: tuple[str, ...]
    paid: bool
    note: str


PLATFORMS: tuple[PlatformSpec, ...] = (
    PlatformSpec(
        "deepseek-chat",
        "DeepSeek Chat",
        KIND_PLAIN,
        False,
        ("DEEPSEEK_API_KEY", "LLM_API_KEY", "API_KEY"),
        False,
        "官方聊天补全。没有官方 web-search 工具，禁止标成联网搜索。",
    ),
    PlatformSpec(
        "openai-chat",
        "OpenAI Chat",
        KIND_PLAIN,
        False,
        ("OPENAI_API_KEY",),
        True,
        "Chat Completions，无 web_search 工具。",
    ),
    PlatformSpec(
        "openai-web-search",
        "OpenAI web_search",
        KIND_WEB_API,
        True,
        ("OPENAI_API_KEY",),
        True,
        "Responses API 官方 web_search 工具。未批准密钥时 stub。",
    ),
    PlatformSpec(
        "qwen-chat",
        "通义千问 Chat",
        KIND_PLAIN,
        False,
        ("DASHSCOPE_API_KEY",),
        False,
        "DashScope 聊天，enable_search 关闭。",
    ),
    PlatformSpec(
        "qwen-web-search",
        "通义千问联网",
        KIND_WEB_API,
        True,
        ("DASHSCOPE_API_KEY",),
        False,
        "DashScope 官方 enable_search。无密钥则 unconfigured。",
    ),
    PlatformSpec(
        "perplexity-sonar",
        "Perplexity Sonar",
        KIND_CONSUMER,
        True,
        ("PERPLEXITY_API_KEY",),
        True,
        "消费级 AI 搜索的官方 API。禁止用普通聊天冒充。未付费 stub。",
    ),
    PlatformSpec(
        "tavily-search",
        "Tavily Search",
        KIND_WEB_API,
        True,
        ("TAVILY_API_KEY",),
        True,
        "官方网页检索 API，不是消费端聊天产品。未批准 stub。",
    ),
    PlatformSpec(
        "gemini-grounding",
        "Gemini Search grounding",
        KIND_WEB_API,
        True,
        ("GEMINI_API_KEY",),
        True,
        "Google 官方 grounding。未批准 stub。",
    ),
)


def platform_by_id(platform_id: str) -> PlatformSpec | None:
    return next((item for item in PLATFORMS if item.id == platform_id), None)


def platform_ids() -> tuple[str, ...]:
    return tuple(item.id for item in PLATFORMS)
