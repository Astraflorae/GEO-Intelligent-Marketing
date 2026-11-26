"""可选的动态渲染。只在静态 HTML 像脚本壳时使用，失败不代表网站没有内容。"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit

from app.diagnosis.extract import PageFacts
from app.diagnosis.fetch import FetchResult, LookupFailed, UnsafeTarget, ensure_public

MAX_CONCURRENT_RENDERS = 1
NAVIGATION_TIMEOUT_MS = 15_000
CONTENT_WAIT_MS = 12_000
SETTLE_MS = 2_000
REUSE_SETTLE_MS = 250
MAX_REQUESTS = 80
MAX_REDIRECTS = 5
THIN_UNITS = 80
HEAVY_TYPES = {"image", "media", "font", "texttrack"}
RENDER_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_RENDERS)


@dataclass
class RenderResult:
    ok: bool
    html: str = ""
    final_url: str = ""
    elapsed_ms: int = 0
    error: str = ""
    browser: str = ""
    blocked: list[str] = field(default_factory=list)
    request_count: int = 0


class Renderer(Protocol):
    def render(self, url: str) -> RenderResult:
        """打开公开页面并返回渲染后的 HTML。失败时 ok 为假，不抛出网络异常。"""


def needs_dynamic_render(page: FetchResult, facts: PageFacts | None) -> bool:
    """首包已经有足够正文时不启动浏览器。脚本壳才进入动态渲染。"""
    if facts is None or not facts.is_html or page.error_kind or not page.body:
        return False
    if facts.units >= THIN_UNITS:
        return False
    sample = page.body.lower()
    markers = (
        "id=app" in sample
        or 'id="app"' in sample
        or "id=root" in sample
        or 'id="root"' in sample
        or 'id="__next"' in sample
        or "id=__next" in sample
        or "__next_data__" in sample
        or "webpackjsonp" in sample
        or "without javascript" in sample
        or "enable javascript" in sample
        or "启用 javascript" in sample
        or "不支持 javascript" in sample
    )
    return markers


def render_added_content(before: PageFacts, after: PageFacts | None) -> bool:
    if after is None:
        return False
    return after.units > before.units or len(after.h1) > len(before.h1) or len(after.h2) > len(before.h2) or after.schema_count > before.schema_count


def browser_request_decision(url: str, resource_type: str, continued: int, redirect_depth: int) -> str:
    """返回 passthrough、allow、skip 或 block。block 只用于不安全地址。"""
    lowered = url.lower()
    if lowered.startswith(("about:", "data:", "blob:")):
        return "passthrough"
    if redirect_depth > MAX_REDIRECTS:
        return "block"
    parts = urlsplit(url)
    if parts.scheme in {"ws", "wss"}:
        probe = f"https://{parts.netloc}{parts.path or '/'}"
    else:
        probe = url
    try:
        ensure_public(probe)
    except (UnsafeTarget, LookupFailed):
        return "block"
    if resource_type in HEAVY_TYPES:
        return "skip"
    if continued >= MAX_REQUESTS:
        return "skip"
    return "allow"


def _honest(message: str) -> str:
    text = message.strip()
    if not text.endswith("。"):
        text += "。"
    if "不能说明网站没有内容" not in text:
        text += "这不能说明网站没有内容。"
    return text


class PlaywrightRenderer:
    def __init__(self, slot_wait: float = 30.0, reuse_browser: bool = False, settle_ms: int | None = None) -> None:
        self.slot_wait = slot_wait
        self.reuse_browser = reuse_browser
        self.settle_ms = SETTLE_MS if settle_ms is None else max(0, int(settle_ms))
        self._lock = threading.Lock()
        self._playwright_cm = None
        self._playwright = None
        self._browser = None
        self._browser_name = ""

    def close(self) -> None:
        with self._lock:
            browser = self._browser
            self._browser = None
            cm = self._playwright_cm
            self._playwright_cm = None
            self._playwright = None
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        if cm is not None:
            try:
                cm.__exit__(None, None, None)
            except Exception:
                pass

    def render(self, url: str) -> RenderResult:
        try:
            ensure_public(url)
        except LookupFailed as exc:
            return RenderResult(ok=False, error=_honest(f"{exc.message}动态渲染没有执行"))
        except UnsafeTarget as exc:
            return RenderResult(ok=False, error=_honest(f"{exc.message}动态渲染没有执行"))
        acquired = RENDER_SLOTS.acquire(timeout=self.slot_wait)
        if not acquired:
            return RenderResult(ok=False, error=_honest("浏览器正被另一次诊断占用，这次没有开始渲染"))
        started = time.perf_counter()
        try:
            return self._open(url, started)
        finally:
            RENDER_SLOTS.release()

    def _open(self, url: str, started: float) -> RenderResult:
        try:
            from playwright.sync_api import TimeoutError as PlaywrightTimeout
            from playwright.sync_api import sync_playwright
        except ImportError:
            return RenderResult(ok=False, error=_honest("运行环境没有安装 Playwright，动态渲染没有执行"), elapsed_ms=_elapsed(started))

        state: dict[str, object] = {"continued": 0, "blocked": []}
        used = ""
        context = None
        own_session = not self.reuse_browser
        try:
            browser, used = self._browser_session()
            if browser is None:
                return RenderResult(ok=False, error=_honest("没有启动 Chrome、Edge 或 Chromium"), elapsed_ms=_elapsed(started))
            context = browser.new_context(locale="zh-CN")
            context.set_default_navigation_timeout(NAVIGATION_TIMEOUT_MS)
            context.set_default_timeout(CONTENT_WAIT_MS)
            page = context.new_page()
            page.route("**/*", lambda route: _route(route, state))
            if hasattr(page, "route_web_socket"):
                try:
                    page.route_web_socket("**/*", lambda socket: _socket(socket, state))
                except Exception:
                    pass
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT_MS)
            except PlaywrightTimeout:
                return RenderResult(ok=False, browser=used, blocked=_blocked(state), error=_honest("打开页面超过 15 秒，没有改为等待网络空闲"), elapsed_ms=_elapsed(started))
            except Exception:
                return RenderResult(ok=False, browser=used, blocked=_blocked(state), error=_honest("浏览器没有完成页面导航"), elapsed_ms=_elapsed(started))
            ready = False
            try:
                page.wait_for_function(
                    r"""() => {
                        const root = document.querySelector('#app, #root, #__next') || document.body;
                        const text = ((root && root.innerText) || '').replace(/\s+/g, ' ').trim();
                        return text.length >= 20;
                    }""",
                    timeout=CONTENT_WAIT_MS,
                )
                ready = True
            except PlaywrightTimeout:
                pass
            if self.reuse_browser:
                if not ready:
                    page.wait_for_timeout(self.settle_ms or REUSE_SETTLE_MS)
            else:
                page.wait_for_timeout(self.settle_ms)
            try:
                page.evaluate(
                    """() => {
                        document.querySelectorAll('details').forEach((node) => { node.open = true; });
                        const locked = document.querySelectorAll('[aria-expanded="false"]');
                        locked.forEach((node, index) => {
                            if (index < 12) {
                                try { node.click(); } catch (error) {}
                            }
                        });
                    }"""
                )
                if not self.reuse_browser:
                    page.wait_for_timeout(800)
            except Exception:
                pass
            html = page.content()
            final_url = page.url
            return RenderResult(
                ok=True,
                html=html,
                final_url=final_url,
                elapsed_ms=_elapsed(started),
                browser=used,
                blocked=_blocked(state),
                request_count=int(state["continued"]),
            )
        except Exception:
            return RenderResult(ok=False, browser=used, error=_honest("动态渲染过程中断"), elapsed_ms=_elapsed(started))
        finally:
            if context is not None:
                try:
                    context.close()
                except Exception:
                    pass
            if own_session:
                self.close()

    def _browser_session(self):
        from playwright.sync_api import sync_playwright

        with self._lock:
            if self.reuse_browser and self._browser is not None:
                return self._browser, self._browser_name
            if self._playwright is None:
                cm = sync_playwright()
                playwright = cm.__enter__()
                self._playwright_cm = cm
                self._playwright = playwright
            else:
                playwright = self._playwright
            browser = None
            used = ""
            for channel in ("chrome", "msedge", ""):
                try:
                    if channel:
                        browser = playwright.chromium.launch(channel=channel, headless=True, timeout=NAVIGATION_TIMEOUT_MS)
                    else:
                        browser = playwright.chromium.launch(headless=True, timeout=NAVIGATION_TIMEOUT_MS)
                    used = channel or "chromium"
                    break
                except Exception:
                    browser = None
            self._browser = browser
            self._browser_name = used
            return browser, used


def _elapsed(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _blocked(state: dict[str, object]) -> list[str]:
    found = state.get("blocked", [])
    return list(found) if isinstance(found, list) else []


def _depth(request: object) -> int:
    depth = 0
    current = getattr(request, "redirected_from", None)
    while current is not None and depth <= MAX_REDIRECTS + 1:
        depth += 1
        current = getattr(current, "redirected_from", None)
    return depth


def _route(route: object, state: dict[str, object]) -> None:
    try:
        request = route.request
        decision = browser_request_decision(request.url, request.resource_type, int(state["continued"]), _depth(request))
        if decision == "passthrough":
            route.continue_()
            return
        if decision == "allow":
            state["continued"] = int(state["continued"]) + 1
            route.continue_()
            return
        blocked = state["blocked"]
        if decision == "block" and isinstance(blocked, list) and len(blocked) < 8:
            blocked.append(request.url[:180])
        route.abort()
    except Exception:
        route.abort()


def _socket(socket: object, state: dict[str, object]) -> None:
    try:
        decision = browser_request_decision(str(getattr(socket, "url", "")), "websocket", 0, 0)
        if decision == "block":
            blocked = state["blocked"]
            if isinstance(blocked, list) and len(blocked) < 8:
                blocked.append(str(getattr(socket, "url", ""))[:180])
            socket.close()
            return
        socket.connect()
    except Exception:
        close = getattr(socket, "close", None)
        if close is not None:
            close()
