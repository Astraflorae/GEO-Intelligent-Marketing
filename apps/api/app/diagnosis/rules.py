"""第一版技术诊断权重。来源说明见同目录 NOTICE。"""

RULE_VERSION = "jianyin-geo-tech-v1"
DISCLAIMER = "这是 GEO 技术诊断评分，不等于真实 AI 推荐率。"
SOURCE_NOTE = "评分取舍借鉴 Auriti-Labs/geo-optimizer-skill（MIT，Copyright (c) 2026 Juan Camilo Auriti）的公开规则，权重是见引独立配置。"

CHECKS: tuple[tuple[str, str], ...] = (
    ("reachability", "网站可访问性"),
    ("https", "HTTPS"),
    ("robots", "robots.txt"),
    ("ai_crawlers", "AI 爬虫规则"),
    ("llms", "llms.txt"),
    ("sitemap", "Sitemap"),
    ("meta", "标题与描述"),
    ("structure", "标题结构"),
    ("schema", "Schema.org"),
    ("citability", "内容可引用性"),
)

POINTS: dict[str, int] = {
    "reachability": 14,
    "https": 6,
    "robots": 8,
    "ai_crawlers": 12,
    "llms": 6,
    "sitemap": 8,
    "meta": 12,
    "structure": 10,
    "schema": 14,
    "citability": 10,
}

assert sum(POINTS.values()) == 100
assert [key for key, _title in CHECKS] == list(POINTS)

BANDS: tuple[tuple[int, int, str, str], ...] = (
    (86, 100, "excellent", "充分"),
    (68, 85, "good", "良好"),
    (36, 67, "foundation", "基础"),
    (0, 35, "critical", "薄弱"),
)

# 公开爬虫名。搜索型和训练型都列出，便于说明谁被允许、谁被限制。
AI_BOTS: tuple[tuple[str, str], ...] = (
    ("GPTBot", "OpenAI 训练爬虫"),
    ("OAI-SearchBot", "OpenAI 搜索爬虫"),
    ("ChatGPT-User", "ChatGPT 用户触发访问"),
    ("ClaudeBot", "Anthropic 训练爬虫"),
    ("Claude-SearchBot", "Anthropic 搜索爬虫"),
    ("PerplexityBot", "Perplexity 搜索爬虫"),
    ("Googlebot", "Google 搜索爬虫"),
    ("Google-Extended", "Google 生成式 AI 控制"),
    ("Applebot-Extended", "Apple 生成式 AI 控制"),
    ("Bytespider", "字节爬虫"),
    ("CCBot", "Common Crawl"),
)

CONTENT_UNITS = 200
TITLE_POINTS = 7
DESCRIPTION_POINTS = 5
SCHEMA_ANY = 6
SCHEMA_ORGANIZATION = 4
SCHEMA_WEBSITE = 2
SCHEMA_RICHNESS = 2
STRUCTURE_H1 = 6
STRUCTURE_H2 = 4
CITABILITY_LENGTH = 4
CITABILITY_LIST = 3
CITABILITY_NUMBER = 3
