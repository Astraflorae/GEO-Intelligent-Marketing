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
    implemented: bool = True
    live_eligible: bool = False
    offline_control: bool = False


PLATFORMS: tuple[PlatformSpec, ...] = (
    PlatformSpec(
        "deepseek-chat",
        "DeepSeek Chat",
        KIND_PLAIN,
        False,
        ("DEEPSEEK_API_KEY", "LLM_API_KEY", "API_KEY"),
        False,
        "离线对照：官方聊天补全，不算 AI 搜索监测。",
        True,
        False,
        True,
    ),
    PlatformSpec(
        "openai-chat",
        "OpenAI Chat",
        KIND_PLAIN,
        False,
        ("OPENAI_API_KEY",),
        True,
        "离线对照：无 web_search 工具。",
        True,
        False,
        True,
    ),
    PlatformSpec(
        "openai-web-search",
        "OpenAI web_search",
        KIND_WEB_API,
        True,
        ("OPENAI_API_KEY",),
        True,
        "官方 web_search。无密钥则需配置，不得进入监测队列。",
        True,
        True,
        False,
    ),
    PlatformSpec(
        "qwen-chat",
        "通义千问 Chat",
        KIND_PLAIN,
        False,
        ("DASHSCOPE_API_KEY",),
        False,
        "离线对照：与联网使用同一通义模型，未开联网。不是通义 App。",
        True,
        False,
        True,
    ),
    PlatformSpec(
        "qwen-web-search",
        "通义千问联网（DashScope）",
        KIND_WEB_API,
        True,
        ("DASHSCOPE_API_KEY",),
        True,
        "官方联网检索：带来源与引用角标。不是通义千问消费端 App。未开通服务或未配置密钥不得入队。",
        True,
        True,
        False,
    ),
    PlatformSpec(
        "doubao-chat",
        "豆包 Chat（方舟）",
        KIND_PLAIN,
        False,
        ("ARK_API_KEY",),
        False,
        "离线对照：与联网使用同一 Doubao 模型，未挂 web_search 工具。不是豆包 App。",
        True,
        False,
        True,
    ),
    PlatformSpec(
        "doubao-web-search",
        "豆包联网（方舟 Responses）",
        KIND_WEB_API,
        True,
        ("ARK_API_KEY",),
        True,
        "官方 Responses API + web_search 工具（豆包搜索 Custom）。不是豆包消费端 App。须在方舟开通模型与豆包搜索组件。",
        True,
        True,
        False,
    ),
    PlatformSpec(
        "perplexity-sonar",
        "Perplexity Sonar",
        KIND_CONSUMER,
        True,
        ("PERPLEXITY_API_KEY",),
        True,
        "消费级 AI 搜索官方 API。无密钥则需配置，不得进入监测队列。",
        True,
        True,
        False,
    ),
    PlatformSpec(
        "tavily-search",
        "Tavily Search",
        KIND_WEB_API,
        True,
        ("TAVILY_API_KEY",),
        True,
        "官方网页检索。无密钥则需配置，不得进入监测队列。",
        True,
        True,
        False,
    ),
    PlatformSpec(
        "gemini-grounding",
        "Gemini Search grounding",
        KIND_WEB_API,
        True,
        ("GEMINI_API_KEY",),
        True,
        "Google 官方 grounding。无密钥则需配置，不得进入监测队列。",
        True,
        True,
        False,
    ),
    PlatformSpec(
        "chatgpt-search-ui",
        "ChatGPT 搜索（消费端页面）",
        KIND_CONSUMER,
        True,
        (),
        True,
        "消费端页面抓取未实现。禁止登录或验证码绕过，不得进入监测队列。",
        False,
        False,
        False,
    ),
)


def platform_by_id(platform_id: str) -> PlatformSpec | None:
    return next((item for item in PLATFORMS if item.id == platform_id), None)


def platform_ids() -> tuple[str, ...]:
    return tuple(item.id for item in PLATFORMS)
