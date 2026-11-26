"""在官网范围内发现并读取少量页面。失败页只记录原因。"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from app.diagnosis.extract import content_units, extract_page, readable_excerpt
from app.diagnosis.fetch import USER_AGENT, Fetcher, FetchResult
from app.diagnosis.render import Renderer, needs_dynamic_render, render_added_content
from app.knowledge.domains import accepted_destination, same_host
from app.knowledge.passages import clean_text
from app.knowledge.extract_info import ItemDraft, extract_items
from app.knowledge.concurrency import DEFAULT_CONCURRENCY, PageGate, clamp_crawl_concurrency
from app.knowledge.limits import MAX_DEPTH, MAX_PAGES, MAX_RENDERS

INTEREST = (
    "关于",
    "品牌",
    "联系",
    "门店",
    "问题",
    "简介",
    "介绍",
    "历程",
    "历史",
    "创始",
    "理念",
    "about",
    "contact",
    "store",
    "faq",
    "service",
    "history",
    "brand",
    "story",
    "founder",
    "intro",
    "company",
    "csr",
    "加盟",
    "招商",
    "合作",
    "join",
    "franchise",
    "partner",
)
STRONG_INTEREST = (
    "history",
    "about",
    "brand",
    "founder",
    "story",
    "intro",
    "历程",
    "简介",
    "关于",
    "创始",
    "品牌",
    "introduction",
    "加盟",
    "招商",
    "join",
    "franchise",
    "partner",
)
SKIP_PARTS = ("/login", "/signin", "/signup", "/register", "/account", "/cart", "/checkout", "/wp-admin", "/wp-login", "/search")
SKIP_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".pdf", ".zip", ".css", ".js", ".mp4")
SKIP_QUERY = ("storeid=", "categoryid=", "productid=", "skuid=", "utm_", "from=")


@dataclass
class CrawlOutcome:
    pages: list["PageDraft"]
    note: str = ""
    timings: dict[str, int] = field(default_factory=dict)


@dataclass
class PageDraft:
    url: str
    final_url: str = ""
    title: str = ""
    summary: str = ""
    status: str = "failed"
    error: str = ""
    extract_mode: str = ""
    depth: int = 0
    redirects: list[str] = field(default_factory=list)
    text: str = ""
    html: str = ""
    items: list[ItemDraft] = field(default_factory=list)
    content_hash: str = ""
    skipped: bool = False
    stage: str = ""
    timings: dict[str, int] = field(default_factory=dict)


@dataclass
class CrawlProgress:
    found: int = 0
    wait: int = 0
    running: int = 0
    done: int = 0
    fail: int = 0
    skipped: int = 0
    current_url: str = ""
    current_stage: str = ""
    concurrency: int = 1
    timings: dict[str, int] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def add_timing(self, key: str, ms: int) -> None:
        with self._lock:
            self.timings[key] = int(self.timings.get(key, 0)) + int(ms)


Progress = Callable[[str, int, int, PageDraft | None], None]


def crawl_site(
    start_url: str,
    fetcher: Fetcher,
    renderer: Renderer | None = None,
    on_progress: Progress | None = None,
    *,
    mode: str = "adaptive",
    concurrency: int = DEFAULT_CONCURRENCY,
    cancel: threading.Event | None = None,
    fingerprints: dict[str, str] | None = None,
    progress_state: CrawlProgress | None = None,
    force_urls: list[str] | None = None,
) -> CrawlOutcome:
    state = progress_state or CrawlProgress()
    gate = PageGate(mode, concurrency)
    state.concurrency = gate.limit
    known = fingerprints or {}
    renders = {"used": 0}
    render_lock = threading.Lock()

    def progress(step: str, found: int, done: int, page: PageDraft | None = None) -> None:
        state.found = found
        state.done = done
        if on_progress is not None:
            on_progress(step, found, done, page)

    def cancelled() -> bool:
        return cancel is not None and cancel.is_set()

    progress("正在读取首页和 robots.txt", 1, 0, None)
    state.current_stage = "http"
    state.current_url = start_url
    home = fetcher.get(start_url)
    state.add_timing("http_ms", home.elapsed_ms)
    landed = home.final_url or start_url
    on_site = accepted_destination(start_url, landed)
    if not on_site:
        page = PageDraft(
            url=start_url,
            final_url=home.final_url,
            status="failed",
            error="页面重定向离开了商家网站。没有保存站外内容。",
            redirects=list(home.redirects),
            stage="http",
            timings={"http_ms": home.elapsed_ms},
        )
        progress("页面重定向离开了商家网站", 1, 1, page)
        return CrawlOutcome([page], timings=dict(state.timings))
    if cancelled():
        return CrawlOutcome([], "采集已停止", dict(state.timings))
    scope = landed
    robots = fetcher.get(_root(scope) + "/robots.txt")
    state.add_timing("http_ms", robots.elapsed_ms)
    robots_text = _robots_document(robots)
    robots_note = "" if robots_text or robots.status_code == 404 else "没有读到可用的 robots.txt。只继续采集首页上的本站链接。"
    home_html, home_mode, home_render_ms = _document(home, renderer, renders, render_lock)
    state.add_timing("playwright_ms", home_render_ms)
    links = _links(home_html, landed) if home_html else []
    sitemap_links: list[str] = []
    if robots_text:
        declared = _sitemap_urls(robots_text)
        if declared and _allowed(robots_text, declared[0]):
            sitemap = fetcher.get(declared[0])
            state.add_timing("http_ms", sitemap.elapsed_ms)
            if sitemap.status_code == 200 and not sitemap.error_kind:
                sitemap_links = _locs(sitemap.body)
    if force_urls:
        chosen = [( _normalize(scope) or scope, 0)]
        blocked = []
        seen = {chosen[0][0]}
        for raw in force_urls:
            url = _normalize(raw)
            if not url or url in seen or not same_host(scope, url):
                continue
            seen.add(url)
            chosen.append((url, 1))
            if len(chosen) >= MAX_PAGES:
                break
    else:
        chosen, blocked = _choose(scope, links, sitemap_links, robots_text or None, True)
    ordered = _render_first(chosen)
    planned = len(ordered) + len(blocked[:3])
    state.found = planned
    state.wait = max(0, len(ordered) - 1)
    progress(robots_note or "正在采集页面", planned, 0, None)
    pages: list[PageDraft] = []

    def finish_page(page: PageDraft) -> None:
        if page.final_url and not accepted_destination(page.url, page.final_url):
            page.status = "failed"
            page.error = "页面重定向离开了商家网站。没有保存站外内容。"
            page.summary = ""
            page.text = ""
            page.items = []
        pages.append(page)
        state.done = len(pages)
        state.fail = sum(1 for item in pages if item.status != "ok")
        state.skipped = sum(1 for item in pages if item.skipped)
        state.wait = max(0, planned - state.done - state.running)
        state.current_url = page.url
        state.current_stage = page.stage or "done"
        for key, value in page.timings.items():
            state.add_timing(key, value)
        progress(f"已处理 {page.url}", planned, len(pages), page)

    first_url, first_depth = ordered[0]
    state.current_stage = "extract"
    first = _page_from(start_url if first_url == ordered[0][0] else first_url, first_depth, home, home_html, home_mode, known)
    first.timings.setdefault("http_ms", home.elapsed_ms)
    first.timings.setdefault("playwright_ms", home_render_ms)
    finish_page(first)
    rest = ordered[1:]
    if cancelled():
        return CrawlOutcome(pages, "采集已停止", dict(state.timings))

    def work(pair: tuple[str, int]) -> PageDraft:
        url, depth = pair
        if cancelled():
            return PageDraft(url=url, status="failed", error="采集已停止。", depth=depth, stage="cancelled")
        gate.acquire()
        state.running += 1
        state.current_url = url
        state.current_stage = "http"
        state.concurrency = gate.limit
        try:
            fetched = fetcher.get(url)
            html, mode, render_ms = _document(fetched, renderer, renders, render_lock)
            page = _page_from(url, depth, fetched, html, mode, known)
            page.timings["http_ms"] = fetched.elapsed_ms
            page.timings["playwright_ms"] = render_ms
            total = fetched.elapsed_ms + render_ms
            gate.release(ok=page.status == "ok", elapsed_ms=total, rate_limited=fetched.status_code == 429)
            return page
        except Exception:
            gate.release(ok=False, elapsed_ms=0)
            return PageDraft(url=url, status="failed", error="这一页没有取回。没有生成内容。", depth=depth, stage="http")
        finally:
            state.running = max(0, state.running - 1)

    if rest and gate.mode == "serial":
        for url, depth in rest:
            if cancelled():
                break
            progress(f"正在采集 {url}", planned, len(pages), None)
            finish_page(work((url, depth)))
    elif rest:
        workers = clamp_crawl_concurrency(gate.target)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(work, item) for item in rest]
            for future in as_completed(futures):
                if cancelled():
                    for pending in futures:
                        pending.cancel()
                    break
                finish_page(future.result())
    for blocked_url in blocked[:3]:
        skipped = PageDraft(url=blocked_url, status="failed", error="robots.txt 不允许抓取这个路径。没有生成该页内容。", depth=1, stage="robots")
        finish_page(skipped)
    if robots_note:
        progress(robots_note, planned, len(pages), None)
    return CrawlOutcome(pages, robots_note, dict(state.timings))


def _document(page: FetchResult, renderer: Renderer | None, renders: dict[str, int], render_lock: threading.Lock | None = None) -> tuple[str, str, int]:
    if page.error_kind or not page.body or not (page.status_code and 200 <= page.status_code < 300):
        return "", "", 0
    facts = extract_page(page)
    if facts is None or not needs_dynamic_render(page, facts):
        return page.body, "static", 0
    lock = render_lock or threading.Lock()
    with lock:
        if renderer is None or renders["used"] >= MAX_RENDERS:
            return page.body, "static", 0
        renders["used"] += 1
    started = time.perf_counter()
    try:
        rendered = renderer.render(page.final_url or page.url)
    except Exception:
        return page.body, "render_failed", int((time.perf_counter() - started) * 1000)
    render_ms = int(getattr(rendered, "elapsed_ms", 0) or (time.perf_counter() - started) * 1000)
    if not rendered.ok or not rendered.html:
        return page.body, "render_failed", render_ms
    rendered_facts = extract_page(FetchResult(url=page.url, final_url=rendered.final_url, status_code=200, headers={"content-type": "text/html"}, body=rendered.html))
    if render_added_content(facts, rendered_facts):
        return rendered.html, "rendered", render_ms
    return page.body, "render_failed", render_ms


def _page_from(url: str, depth: int, fetched: FetchResult, html: str, mode: str, fingerprints: dict[str, str] | None = None) -> PageDraft:
    redirects = list(fetched.redirects)
    digest = hashlib.sha256((html or "").encode("utf-8", errors="ignore")).hexdigest() if html else ""
    known = fingerprints or {}
    if digest and (known.get(url) == digest or known.get(fetched.final_url or "") == digest):
        return PageDraft(
            url=url,
            final_url=fetched.final_url or url,
            title="",
            summary="内容指纹未变，跳过重复抽取。",
            status="ok",
            extract_mode="unchanged",
            depth=depth,
            redirects=redirects,
            content_hash=digest,
            skipped=True,
            stage="skip",
        )
    extract_at = time.perf_counter()
    text = clean_text(html) if html else ""
    extra = {"content_hash": digest, "stage": "extract"}
    if fetched.error_kind or not fetched.status_code or not (200 <= fetched.status_code < 300):
        return PageDraft(url=url, final_url=fetched.final_url, status="failed", error=fetched.error or "页面没有取回。没有生成内容。", depth=depth, extract_mode=mode, redirects=redirects, timings={"extract_ms": int((time.perf_counter() - extract_at) * 1000)}, **extra)
    if not html:
        return PageDraft(url=url, final_url=fetched.final_url, status="failed", error="没有可解析的 HTML。没有生成内容。", depth=depth, redirects=redirects, timings={"extract_ms": int((time.perf_counter() - extract_at) * 1000)}, **extra)
    facts = extract_page(FetchResult(url=url, final_url=fetched.final_url, status_code=200, headers={"content-type": "text/html"}, body=html))
    title = (facts.title if facts else "")[:200]
    summary = readable_excerpt(facts.text, 180) if facts else ""
    items = extract_items(html)
    note = ""
    if mode == "render_failed":
        note = "动态渲染没有增加可见正文。以下内容只来自已取回的 HTML，不能说明页面没有其他信息。"
    extract_ms = int((time.perf_counter() - extract_at) * 1000)
    extra["timings"] = {"extract_ms": extract_ms}
    if _image_only(html, text, items):
        return PageDraft(
            url=url,
            final_url=fetched.final_url or url,
            title=title,
            summary=summary,
            status="failed",
            error="页面主要是图片，没有抽出可读正文。未做 OCR，不能当作已采集到文字。",
            extract_mode=mode or "static",
            depth=depth,
            redirects=redirects,
            **extra,
        )
    extra["stage"] = "done"
    return PageDraft(
        url=url,
        final_url=fetched.final_url or url,
        title=title,
        summary=summary,
        status="ok",
        error=note,
        extract_mode=mode or "static",
        depth=depth,
        redirects=redirects,
        text=text,
        html=html,
        items=items,
        **extra,
    )


def _image_only(html: str, text: str, items: list[ItemDraft]) -> bool:
    if content_units(text) >= 24:
        return False
    images = len(re.findall(r"<img\b", html, flags=re.I))
    if images < 3:
        return False
    return not any(item.kind != "brand_name" for item in items)


def _choose(start: str, links: list[str], sitemap: list[str], robots_text: str | None, expand: bool) -> tuple[list[tuple[str, int]], list[str]]:
    ordered = [_normalize(start)]
    blocked: list[str] = []
    if expand:
        pool = sitemap + links
        pool.sort(key=lambda item: (_link_rank(item), len(item)))
        for raw in pool:
            url = _normalize(raw)
            if not url or not same_host(start, url) or url in ordered or url in blocked:
                continue
            if _skip(url):
                continue
            if robots_text is not None and not _allowed(robots_text, url):
                blocked.append(url)
                continue
            ordered.append(url)
            if len(ordered) >= MAX_PAGES:
                break
    paired = [(url, 0 if index == 0 else min(1, MAX_DEPTH)) for index, url in enumerate(ordered[:MAX_PAGES])]
    return paired, blocked


def _link_rank(url: str) -> int:
    lowered = url.lower()
    if any(word in lowered for word in STRONG_INTEREST):
        return 0
    if any(word in lowered for word in INTEREST):
        return 1
    if urlsplit(url).query:
        return 3
    return 2


def _render_first(chosen: list[tuple[str, int]]) -> list[tuple[str, int]]:
    if len(chosen) <= 1:
        return chosen
    home, rest = chosen[0], chosen[1:]
    rest.sort(key=lambda item: (_link_rank(item[0]), len(item[0])))
    return [home, *rest]


def _robots_document(page: FetchResult) -> str:
    if page.error_kind or page.status_code != 200 or not page.body:
        return ""
    sample = page.body.lstrip().lower()
    if sample.startswith("<") or "user-agent" not in sample and "disallow" not in sample and "sitemap:" not in sample:
        return ""
    return page.body


def _allowed(robots_text: str, url: str) -> bool:
    parser = RobotFileParser()
    parser.parse(robots_text.splitlines())
    return bool(parser.can_fetch(USER_AGENT, url))


def _skip(url: str) -> bool:
    parts = urlsplit(url)
    path = parts.path.lower()
    query = parts.query.lower()
    if any(part in path for part in SKIP_PARTS):
        return True
    if any(token in query for token in SKIP_QUERY):
        return True
    return path.endswith(SKIP_EXT)


def _normalize(url: str) -> str:
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return ""
    path = parts.path or "/"
    if len(parts.query) > 80:
        return ""
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def _root(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _sitemap_urls(text: str) -> list[str]:
    found: list[str] = []
    for line in text.splitlines():
        if line.lower().startswith("sitemap:"):
            value = line.split(":", 1)[1].strip()
            if value.lower().startswith(("http://", "https://")) and value not in found:
                found.append(value)
    return found


def _locs(xml: str) -> list[str]:
    return [item.strip() for item in re.findall(r"<loc>\s*([^<]+)\s*</loc>", xml, flags=re.I)][:40]


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript"}:
            self.skip += 1
            return
        if self.skip or tag != "a":
            return
        href = dict(attrs).get("href") or ""
        if href:
            self.hrefs.append(href)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"}:
            self.skip = max(0, self.skip - 1)


def _links(html: str, base: str) -> list[str]:
    parser = _Links()
    parser.feed(html)
    parser.close()
    found: list[str] = []
    for href in parser.hrefs:
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        absolute = _normalize(urljoin(base, href))
        if absolute and absolute not in found:
            found.append(absolute)
    return found
