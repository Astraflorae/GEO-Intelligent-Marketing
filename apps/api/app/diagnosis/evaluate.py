"""诊断评测。按真实请求顺序执行，不填补未发生的结果。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.diagnosis.checks import (
    CheckDraft,
    ai_crawler_check,
    citability_check,
    html_facts,
    https_check,
    llms_check,
    meta_check,
    reachability_check,
    robots_check,
    schema_check,
    sitemap_check,
    structure_check,
)
from app.diagnosis.extract import PageFacts, readable_excerpt
from app.diagnosis.fetch import FetchResult, Fetcher
from app.diagnosis.render import PlaywrightRenderer, Renderer, RenderResult, needs_dynamic_render, render_added_content
from app.diagnosis.rules import DISCLAIMER, POINTS
from app.diagnosis.score import band_for, summary_for, total_score

StepCallback = Callable[[str, CheckDraft | None], None]


@dataclass
class Evaluation:
    final_url: str
    score: int
    band: str
    band_label: str
    checks: list[CheckDraft]
    summary: str
    extract_mode: str
    extract_evidence: dict[str, object]


def _origin(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return ""
    return f"{parts.scheme}://{parts.netloc}"


def _sitemaps(text: str) -> list[str]:
    found: list[str] = []
    for line in text.splitlines():
        if line.lower().startswith("sitemap:"):
            value = line[len("sitemap:") :].strip()
            if value.lower().startswith(("http://", "https://")) and value not in found:
                found.append(value)
    return found


HTML_ITEMS = (
    ("meta", "标题与描述", 6, meta_check),
    ("structure", "标题结构", 7, structure_check),
    ("schema", "Schema.org", 8, schema_check),
    ("citability", "内容可引用性", 9, citability_check),
)


def _bits(prefix: str, facts: PageFacts | None) -> dict[str, object]:
    if facts is None:
        return {f"{prefix}文本单位": 0, f"{prefix}H1数量": 0, f"{prefix}H2数量": 0, f"{prefix}结构化类型": [], f"{prefix}正文摘录": ""}
    return {
        f"{prefix}文本单位": facts.units,
        f"{prefix}H1数量": len(facts.h1),
        f"{prefix}H2数量": len(facts.h2),
        f"{prefix}结构化类型": list(facts.types),
        f"{prefix}正文摘录": readable_excerpt(facts.text, 180),
    }


def _unjudged(key: str, title: str, order: int, reason: str, static_bits: dict[str, object]) -> CheckDraft:
    evidence: dict[str, object] = {"提取方式": "动态渲染失败", "原因": reason}
    evidence.update(static_bits)
    detail = reason if "不能说明网站没有内容" in reason else f"{reason}这不能说明网站没有内容。"
    return CheckDraft(
        key,
        title,
        "unable",
        0,
        POINTS[key],
        "动态渲染没有完成。",
        detail,
        "请稍后重试。这次没有用渲染后的页面下结论，不能据此认为网站没有正文、标题或结构化数据。",
        evidence,
        order,
    )


def _stamp(check: CheckDraft, mode: str, elapsed_ms: int) -> None:
    if mode == "rendered":
        check.evidence["提取方式"] = "Playwright 渲染后的 DOM"
        check.evidence["渲染耗时毫秒"] = elapsed_ms
        return
    check.evidence["提取方式"] = "静态 HTML"


def evaluate(url: str, fetcher: Fetcher, on_step: StepCallback | None = None, renderer: Renderer | None = None) -> Evaluation:
    def step(name: str, check: CheckDraft | None = None) -> None:
        if on_step is not None:
            on_step(name, check)

    checks: list[CheckDraft] = []

    def add(check: CheckDraft) -> None:
        checks.append(check)
        step(check.title, check)

    step("正在请求网页")
    page = fetcher.get(url)
    add(reachability_check(page))
    add(https_check(page))
    base = page.final_url or url
    root = _origin(base)

    step("正在读取 robots.txt")
    robots = fetcher.get(f"{root}/robots.txt") if root else page
    add(robots_check(robots))
    add(ai_crawler_check(robots, base))

    step("正在查找 llms.txt")
    llms = fetcher.get(f"{root}/llms.txt") if root else page
    add(llms_check(llms))

    step("正在查找 Sitemap")
    declared_url = ""
    if robots.status_code == 200 and not robots.error_kind:
        declared = _sitemaps(robots.body)
        declared_url = declared[0] if declared else ""
    declared_page = fetcher.get(declared_url) if declared_url else None
    fallback = None if declared_page is not None or not root else fetcher.get(f"{root}/sitemap.xml")
    add(sitemap_check(declared_page, fallback))

    step("正在解析网页")
    static_facts = html_facts(page)
    mode = "static"
    rendered_facts: PageFacts | None = None
    document: FetchResult = page
    render_result = RenderResult(ok=False)
    reason = ""
    if static_facts is not None and needs_dynamic_render(page, static_facts):
        step("正在渲染网页")
        engine = renderer if renderer is not None else PlaywrightRenderer()
        try:
            render_result = engine.render(page.final_url or url)
        except Exception:
            render_result = RenderResult(ok=False, error="动态渲染过程中断。这不能说明网站没有内容。")
        if render_result.ok and render_result.html:
            rendered_page = FetchResult(
                url=page.url,
                final_url=render_result.final_url or page.final_url,
                status_code=200,
                headers={"content-type": "text/html"},
                body=render_result.html,
            )
            rendered_facts = html_facts(rendered_page)
            if render_added_content(static_facts, rendered_facts) and rendered_facts is not None:
                mode = "rendered"
                document = rendered_page
            else:
                mode = "render_failed"
                reason = "渲染已经结束，但没有比静态 HTML 提取到更多可见正文。没有改为等待网络空闲。"
        else:
            mode = "render_failed"
            reason = render_result.error or "动态渲染没有完成。"

    active_facts = rendered_facts if mode == "rendered" else static_facts
    if mode == "render_failed":
        for key, title, order, _checker in HTML_ITEMS:
            add(_unjudged(key, title, order, reason, _bits("静态", static_facts)))
    else:
        for key, _title, _order, checker in HTML_ITEMS:
            check = checker(document, active_facts)
            _stamp(check, mode, render_result.elapsed_ms)
            add(check)

    evidence: dict[str, object] = {"方式": mode}
    evidence.update(_bits("静态", static_facts))
    if mode != "static":
        evidence["渲染成功"] = mode == "rendered"
        evidence["耗时毫秒"] = render_result.elapsed_ms
        evidence["浏览器"] = render_result.browser
        evidence["等待策略"] = "等待可见文本出现，不等待网络空闲"
        evidence["请求数"] = render_result.request_count
        evidence["拦截地址"] = render_result.blocked
    if mode == "rendered":
        evidence.update(_bits("渲染", rendered_facts))
        official = {item.key: item for item in checks}
        evidence["对比"] = [
            {
                "项目": title,
                "静态分": checker(page, static_facts).score,
                "渲染分": official[key].score,
            }
            for key, title, _order, checker in HTML_ITEMS
        ]
    if reason:
        evidence["原因"] = reason

    step("正在计算评分")
    score = total_score([item.score for item in checks])
    band, label = band_for(score)
    missing = checks[0].status == "unable"
    summary = summary_for(score, label, missing)
    if mode == "rendered":
        summary = summary.replace(DISCLAIMER, "标题、结构、结构化数据和正文按渲染后的页面、原有规则计分。") + DISCLAIMER
    elif mode == "render_failed":
        summary = summary.replace(DISCLAIMER, "动态渲染没有完成，相关项目记为无法检测。这不能说明网站没有内容。") + DISCLAIMER
    if DISCLAIMER not in summary:
        summary = f"{summary}{DISCLAIMER}"
    return Evaluation(page.final_url, score, band, label, checks, summary, mode, evidence)
