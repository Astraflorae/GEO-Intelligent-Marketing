"""单项检测。每项都带证据、分数和状态，不生成随机结果。"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from app.diagnosis.advise import suggestion
from app.diagnosis.extract import PageFacts, content_units, extract_page, looks_like_html, readable_excerpt
from app.diagnosis.fetch import FetchResult
from app.diagnosis.rules import (
    AI_BOTS,
    CITABILITY_LENGTH,
    CITABILITY_LIST,
    CITABILITY_NUMBER,
    CONTENT_UNITS,
    DESCRIPTION_POINTS,
    POINTS,
    SCHEMA_ANY,
    SCHEMA_ORGANIZATION,
    SCHEMA_RICHNESS,
    SCHEMA_WEBSITE,
    STRUCTURE_H1,
    STRUCTURE_H2,
    TITLE_POINTS,
)

ORGANIZATION_TYPES = {"Organization", "LocalBusiness", "Dentist", "MedicalBusiness", "MedicalClinic", "Store", "Restaurant", "FoodEstablishment", "Hotel", "ProfessionalService"}


@dataclass
class CheckDraft:
    key: str
    title: str
    status: str
    score: int
    max_score: int
    summary: str
    detail: str
    suggestion: str
    evidence: dict[str, object] = field(default_factory=dict)
    sort_order: int = 0


def _check(key: str, title: str, order: int, status: str, score: int, summary: str, detail: str, evidence: dict[str, object]) -> CheckDraft:
    return CheckDraft(key, title, status, score, POINTS[key], summary, detail, suggestion(key, status), evidence, order)


def _excerpt(text: str, limit: int = 240) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[:limit] + "…"


def reachability_check(page: FetchResult) -> CheckDraft:
    evidence: dict[str, object] = {
        "请求地址": page.url,
        "最终地址": page.final_url,
        "状态码": page.status_code,
        "耗时毫秒": page.elapsed_ms,
        "内容类型": page.headers.get("content-type", ""),
        "X-Robots-Tag": page.headers.get("x-robots-tag", ""),
    }
    if page.error_kind:
        evidence["原因"] = page.error
        return _check("reachability", "网站可访问性", 0, "unable", 0, "网页没有取回。", page.error or "请求没有完成。", evidence)
    status = page.status_code or 0
    robots_header = page.headers.get("x-robots-tag", "").lower()
    if 200 <= status < 300:
        if "noindex" in robots_header:
            return _check("reachability", "网站可访问性", 0, "warn", POINTS["reachability"], f"网页返回 {status}，但响应头声明 noindex。", "网站可以打开。noindex 影响的是部分搜索引擎的收录，不是网站打不开。", evidence)
        return _check("reachability", "网站可访问性", 0, "pass", POINTS["reachability"], f"网页返回 {status}。", "服务器在限制内返回了页面。", evidence)
    return _check("reachability", "网站可访问性", 0, "fail", 0, f"网页返回 {status}。", "地址有响应，但不是成功状态。", evidence)


def https_check(page: FetchResult) -> CheckDraft:
    target = page.final_url or page.url
    scheme = urlsplit(target).scheme if target else ""
    evidence = {"最终地址": page.final_url, "协议": scheme}
    if page.error_kind or not page.final_url:
        return _check("https", "HTTPS", 1, "unable", 0, "没有最终地址，无法确认协议。", page.error or "请求没有完成。", evidence)
    if scheme == "https":
        return _check("https", "HTTPS", 1, "pass", POINTS["https"], "最终地址使用 HTTPS。", "诊断跟随重定向后看到的是加密地址。", evidence)
    return _check("https", "HTTPS", 1, "fail", 0, "最终地址不是 HTTPS。", "页面可以打开，但传输没有加密。", evidence)


def _robots_text(page: FetchResult) -> str:
    if page.error_kind or page.status_code != 200:
        return ""
    if "html" in page.headers.get("content-type", "").lower():
        return ""
    return page.body


def robots_check(page: FetchResult) -> CheckDraft:
    evidence: dict[str, object] = {"地址": page.url, "状态码": page.status_code, "原因": page.error, "摘录": _excerpt(page.body)}
    if page.error_kind in {"dns", "timeout", "network", "blocked", "redirect", "too_large"}:
        return _check("robots", "robots.txt", 2, "unable", 0, "没有读到 robots.txt。", "规则文件这次不可用。不能据此判断爬虫是否被禁止。", evidence)
    if page.status_code == 404 or (page.status_code is not None and 400 <= page.status_code < 500 and page.status_code != 429):
        return _check("robots", "robots.txt", 2, "warn", POINTS["robots"], "没有 robots.txt。协议默认允许抓取。", "文件不存在不表示 AI 无法访问网站。抓取器按 RFC 9309 可以把缺失视为允许。", evidence)
    if page.status_code != 200:
        return _check("robots", "robots.txt", 2, "unable", 0, "robots.txt 没有成功返回。", "5xx、429 或空响应时，抓取器可能暂时视为限制，但本次没有读到规则，不能写成已经封禁。", evidence)
    if "html" in page.headers.get("content-type", "").lower() or (page.body.lstrip()[:1] == "<" and "user-agent" not in page.body.lower()):
        return _check("robots", "robots.txt", 2, "fail", 0, "地址有响应，但内容不像 robots.txt。", "返回了网页而不是规则文本。", evidence)
    return _check("robots", "robots.txt", 2, "pass", POINTS["robots"], "已读到 robots.txt。", "下面的爬虫判断使用的是这份文本。", evidence)


def ai_crawler_check(page: FetchResult, target_url: str) -> CheckDraft:
    evidence: dict[str, object] = {"依据地址": page.url, "状态码": page.status_code}
    empty_rules = page.status_code == 200 and not page.error_kind and not page.body.strip() and "html" not in page.headers.get("content-type", "").lower()
    if empty_rules:
        names = [f"{label}（{bot}）" for bot, label in AI_BOTS]
        evidence["默认允许"] = names
        return _check("ai_crawlers", "AI 爬虫规则", 3, "pass", POINTS["ai_crawlers"], "robots.txt 为空，列出的 AI 爬虫按协议允许。", "空规则文件不会产生 Disallow。", evidence)
    if page.error_kind or page.status_code != 200 or not _robots_text(page):
        if page.status_code == 404 or (page.status_code is not None and 400 <= page.status_code < 500 and page.status_code != 429 and not page.error_kind):
            names = [f"{label}（{bot}）" for bot, label in AI_BOTS]
            evidence["默认允许"] = names
            return _check("ai_crawlers", "AI 爬虫规则", 3, "pass", POINTS["ai_crawlers"], "没有 robots.txt，列出的 AI 爬虫按协议默认允许。", "这是缺失文件时的默认结果，不是网站单独声明的允许名单。", evidence)
        return _check("ai_crawlers", "AI 爬虫规则", 3, "unable", 0, "无法判断 AI 爬虫规则。", "没有可读的 robots.txt。不能把这次失败写成爬虫已被封禁。", evidence)
    parser = RobotFileParser()
    parser.parse(page.body.splitlines())
    allowed: list[str] = []
    blocked: list[str] = []
    for bot, label in AI_BOTS:
        line = f"{label}（{bot}）"
        if parser.can_fetch(bot, target_url):
            allowed.append(line)
        else:
            blocked.append(line)
    evidence["允许"] = allowed
    evidence["限制"] = blocked
    if not blocked:
        return _check("ai_crawlers", "AI 爬虫规则", 3, "pass", POINTS["ai_crawlers"], "列出的 AI 爬虫都可以抓取这个地址。", "判断依据是 robots.txt 对目标路径的 Allow 和 Disallow。", evidence)
    if not allowed:
        return _check("ai_crawlers", "AI 爬虫规则", 3, "fail", 0, "列出的 AI 爬虫都被限制。", "规则禁止的是这些爬虫，不代表普通人打不开网站。", evidence)
    score = round(POINTS["ai_crawlers"] * len(allowed) / len(AI_BOTS))
    return _check("ai_crawlers", "AI 爬虫规则", 3, "warn", score, f"{len(blocked)} 个列出的爬虫被限制，{len(allowed)} 个仍可抓取。", "部分放行只计相应比例的分。", evidence)


def llms_check(page: FetchResult) -> CheckDraft:
    evidence: dict[str, object] = {"地址": page.url, "状态码": page.status_code, "摘录": _excerpt(page.body)}
    if page.error_kind:
        detail = page.error or "请求没有完成。"
        return _check("llms", "llms.txt", 4, "unable", 0, "没有取回 llms.txt。", f"{detail}缺少这份文件本身不能说明网站无法被访问。", evidence)
    if page.status_code == 200 and page.body.strip() and "html" not in page.headers.get("content-type", "").lower():
        text = page.body
        has_heading = any(line.startswith("#") for line in text.splitlines())
        links = text.lower().count("http")
        score = 4 + (1 if has_heading else 0) + (1 if links else 0)
        evidence["有标题"] = has_heading
        evidence["链接数"] = links
        return _check("llms", "llms.txt", 4, "pass", min(score, POINTS["llms"]), "网站根目录提供了 llms.txt。", "这份文件是可选索引。它的存在不提高真实推荐率，只说明站点准备了机器可读目录。", evidence)
    return _check("llms", "llms.txt", 4, "warn", 0, "没有可用的 llms.txt。", "llms.txt 不是强制标准。缺失只说明没有这份索引，不能解释为 AI 无法访问网站。", evidence)


def sitemap_check(declared: FetchResult | None, fallback: FetchResult | None) -> CheckDraft:
    page = declared or fallback
    evidence: dict[str, object] = {
        "来源": "robots.txt 声明" if declared else "常规路径 /sitemap.xml",
        "地址": page.url if page else "",
        "状态码": page.status_code if page else None,
        "原因": page.error if page else "",
    }
    if page is None:
        return _check("sitemap", "Sitemap", 5, "warn", 0, "没有发现 Sitemap。", "robots.txt 未声明，/sitemap.xml 也没有成功返回。", evidence)
    if page.error_kind:
        detail = page.error or "请求没有完成。"
        return _check("sitemap", "Sitemap", 5, "unable", 0, "Sitemap 这次没有取回。", f"{detail}缺少 Sitemap 本身不能说明网站无法被访问。", evidence)
    body = page.body.lstrip()[:200].lower()
    xml = page.status_code == 200 and ("xml" in page.headers.get("content-type", "").lower() or body.startswith("<?xml") or body.startswith("<urlset") or body.startswith("<sitemapindex"))
    if xml:
        return _check("sitemap", "Sitemap", 5, "pass", POINTS["sitemap"], "已取回 Sitemap。", "只确认文件可以访问，没有逐条抓取其中的网址。", evidence)
    if declared and page.status_code == 200:
        return _check("sitemap", "Sitemap", 5, "warn", 4, "声明了 Sitemap，但内容不像 XML。", "地址有响应，格式无法确认。", evidence)
    return _check("sitemap", "Sitemap", 5, "warn", 0, "没有可用的 Sitemap。", "缺少 Sitemap 不会使网站无法被访问。", evidence)


def meta_check(page: FetchResult, facts: PageFacts | None) -> CheckDraft:
    if facts is None:
        return _check("meta", "标题与描述", 6, "unable", 0, "无法检查标题和描述。", page.error or "页面不是可解析的 HTML。", {"原因": page.error or "没有 HTML"})
    title = facts.title
    description = facts.description
    evidence = {"标题": title, "标题长度": len(title), "描述": description, "描述长度": len(description)}
    score = 0
    notes: list[str] = []
    if title:
        score += TITLE_POINTS
        if len(title) < 4 or len(title) > 70:
            notes.append("标题过短或过长")
    else:
        notes.append("没有标题")
    if description:
        score += DESCRIPTION_POINTS
        if len(description) < 20 or len(description) > 180:
            notes.append("描述过短或过长")
    else:
        notes.append("没有 meta description")
    if not title:
        return _check("meta", "标题与描述", 6, "fail", score, "页面没有标题。", "；".join(notes) + "。", evidence)
    if notes:
        return _check("meta", "标题与描述", 6, "warn", score, "标题或描述不完整。", "；".join(notes) + "。", evidence)
    return _check("meta", "标题与描述", 6, "pass", score, "标题和描述都存在。", "两项都已从页面读到。", evidence)


def structure_check(page: FetchResult, facts: PageFacts | None) -> CheckDraft:
    if facts is None:
        return _check("structure", "标题结构", 7, "unable", 0, "无法检查标题结构。", page.error or "页面不是可解析的 HTML。", {"原因": page.error or "没有 HTML"})
    evidence = {"H1": facts.h1, "H1数量": len(facts.h1), "H2数量": len(facts.h2), "H2": facts.h2[:6]}
    score = 0
    if len(facts.h1) == 1:
        score += STRUCTURE_H1
    elif len(facts.h1) > 1:
        score += 3
    if facts.h2:
        score += STRUCTURE_H2
    if not facts.h1 and not facts.h2:
        return _check("structure", "标题结构", 7, "fail", 0, "没有 H1 或 H2。", "页面缺少可读的标题层级。", evidence)
    if len(facts.h1) != 1 or not facts.h2:
        return _check("structure", "标题结构", 7, "warn", score, "标题层级不完整。", "一个清晰的 H1 和若干 H2 更容易被引用。多个 H1 只计部分分。", evidence)
    return _check("structure", "标题结构", 7, "pass", score, "有一个 H1，并且有 H2。", "标题层级来自页面源码，不是视觉样式。", evidence)


def schema_check(page: FetchResult, facts: PageFacts | None) -> CheckDraft:
    if facts is None:
        return _check("schema", "Schema.org", 8, "unable", 0, "无法检查结构化数据。", page.error or "页面不是可解析的 HTML。", {"原因": page.error or "没有 HTML"})
    types = facts.types
    evidence: dict[str, object] = {"类型": types, "条目数": facts.schema_count, "字段较完整": facts.rich, "解析问题": facts.schema_error}
    if facts.schema_error and not types:
        return _check("schema", "Schema.org", 8, "warn", 0, "发现 JSON-LD，但没有解析成功。", facts.schema_error + "。", evidence)
    if not types:
        return _check("schema", "Schema.org", 8, "warn", 0, "没有读到 Schema.org 类型。", "没有 JSON-LD 不等于爬虫不能读取可见正文。", evidence)
    score = SCHEMA_ANY
    if any(name in ORGANIZATION_TYPES or name.endswith("Business") for name in types):
        score += SCHEMA_ORGANIZATION
    if "WebSite" in types:
        score += SCHEMA_WEBSITE
    if facts.rich:
        score += SCHEMA_RICHNESS
    return _check("schema", "Schema.org", 8, "pass", score, "已识别结构化数据：" + "、".join(types) + "。", "类型来自页面中的 JSON-LD，包含 @graph。", evidence)


def citability_check(page: FetchResult, facts: PageFacts | None) -> CheckDraft:
    if facts is None:
        return _check("citability", "内容可引用性", 9, "unable", 0, "无法评估正文。", page.error or "页面不是可解析的 HTML。", {"原因": page.error or "没有 HTML"})
    units = facts.units or content_units(facts.text)
    evidence = {"文本单位": units, "有列表或表格": facts.has_list_or_table, "有数字": facts.has_number, "正文摘录": readable_excerpt(facts.text, 180)}
    score = 0
    if units >= CONTENT_UNITS:
        score += CITABILITY_LENGTH
    if facts.has_list_or_table:
        score += CITABILITY_LIST
    if facts.has_number:
        score += CITABILITY_NUMBER
    if units < 40 and not facts.has_list_or_table:
        return _check("citability", "内容可引用性", 9, "fail", score, "几乎没有可提取的正文。", f"当前约 {units} 个字词单位。这是启发式估计，不是推荐概率。", evidence)
    if score < POINTS["citability"]:
        return _check("citability", "内容可引用性", 9, "warn", score, "可供引用的原文偏少。", f"约 {units} 个字词单位。中文按字计，英文按词计。", evidence)
    return _check("citability", "内容可引用性", 9, "pass", score, "正文、结构和数字都具备基本可引用性。", "这只说明页面上有可复制的信息，不代表会被 AI 推荐。", evidence)


def html_facts(page: FetchResult) -> PageFacts | None:
    if page.error_kind or not page.status_code or not (200 <= page.status_code < 300):
        return None
    if not looks_like_html(page):
        return None
    return extract_page(page)
