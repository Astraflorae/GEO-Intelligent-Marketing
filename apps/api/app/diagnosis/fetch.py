"""带超时、体积、重定向和地址限制的网页获取。"""

from __future__ import annotations

import ipaddress
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit, urlunsplit

import httpx

MAX_BYTES = 1_500_000
TIMEOUT = httpx.Timeout(15.0, connect=8.0)
MAX_REDIRECTS = 5
USER_AGENT = "JianYinGEO/1.0 (technical diagnosis; not a training crawler)"
ACCEPT_HTML = "text/html,application/xhtml+xml,text/plain,application/xml;q=0.9,*/*;q=0.1"

BLOCKED_HOSTS = {"localhost", "localhost.localdomain", "metadata.google.internal"}


class UnsafeTarget(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class LookupFailed(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


@dataclass
class FetchResult:
    url: str
    final_url: str = ""
    status_code: int | None = None
    headers: dict[str, str] = field(default_factory=dict)
    body: str = ""
    error: str = ""
    error_kind: str = ""
    elapsed_ms: int = 0
    redirects: list[str] = field(default_factory=list)


class Fetcher(Protocol):
    def get(self, url: str) -> FetchResult:
        """取回一个公开地址。失败时返回结果，不抛出网络异常。"""


def is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(ip.is_global)


def ensure_public(url: str) -> str:
    """拒绝非网页协议、带账号的地址，以及本地、内网和保留地址。"""
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise UnsafeTarget("只接受 http 或 https 网址。")
    if parts.username or parts.password:
        raise UnsafeTarget("网址里不能带账号。")
    host = parts.hostname
    if host is None:
        raise UnsafeTarget("网址缺少主机名。")
    lowered = host.lower().rstrip(".")
    if lowered in BLOCKED_HOSTS or lowered.endswith((".local", ".internal", ".localhost")):
        raise UnsafeTarget("这个地址不能用于诊断。")
    try:
        addresses = [ipaddress.ip_address(lowered)]
    except ValueError:
        try:
            infos = socket.getaddrinfo(lowered, None)
        except socket.gaierror as exc:
            raise LookupFailed("域名没有解析结果。") from exc
        addresses = []
        for info in infos:
            addresses.append(ipaddress.ip_address(info[4][0]))
        if not addresses:
            raise LookupFailed("域名没有解析结果。")
    for address in addresses:
        if not is_public_ip(address):
            raise UnsafeTarget("这个地址指向本地或内网，已拒绝。")
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))


class SafeFetcher:
    def __init__(self, min_host_interval: float = 0.05) -> None:
        self.min_host_interval = max(0.0, float(min_host_interval))
        self._local = threading.local()
        self._host_lock = threading.Lock()
        self._last_host: dict[str, float] = {}

    def close(self) -> None:
        client = getattr(self._local, "client", None)
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
            self._local.client = None

    def _client(self) -> httpx.Client:
        client = getattr(self._local, "client", None)
        if client is None:
            def guard(request: httpx.Request) -> None:
                ensure_public(str(request.url))

            client = httpx.Client(
                timeout=TIMEOUT,
                follow_redirects=True,
                max_redirects=MAX_REDIRECTS,
                trust_env=False,
                event_hooks={"request": [guard]},
                headers={"User-Agent": USER_AGENT},
            )
            self._local.client = client
        return client

    def _pace(self, url: str) -> None:
        host = (urlsplit(url).netloc or "").lower()
        if not host or self.min_host_interval <= 0:
            return
        delay = 0.0
        with self._host_lock:
            now = time.monotonic()
            ready = self._last_host.get(host, 0.0) + self.min_host_interval
            if ready > now:
                delay = min(ready - now, 2.0)
                self._last_host[host] = ready
            else:
                self._last_host[host] = now
        if delay > 0:
            time.sleep(delay)

    def get(self, url: str) -> FetchResult:
        started = time.perf_counter()
        try:
            target = ensure_public(url)
        except LookupFailed as exc:
            return FetchResult(url=url, error=exc.message, error_kind="dns")
        except UnsafeTarget as exc:
            return FetchResult(url=url, error=exc.message, error_kind="blocked")

        def guard(request: httpx.Request) -> None:
            ensure_public(str(request.url))

        last_timeout: FetchResult | None = None
        retried_429 = False
        for encoding in ("gzip, deflate", "identity"):
            self._pace(target)
            try:
                result = self._download(url, target, guard, started, encoding)
            except UnsafeTarget as exc:
                return _finish(url, "", None, {}, "", exc.message, "blocked", started)
            except LookupFailed as exc:
                return _finish(url, "", None, {}, "", exc.message, "dns", started)
            except httpx.TooManyRedirects:
                return _finish(url, "", None, {}, "", "重定向次数超过 5 次。", "redirect", started)
            except httpx.TimeoutException:
                last_timeout = _finish(url, "", None, {}, "", "请求超时。", "timeout", started)
                continue
            except httpx.HTTPError as exc:
                return _finish(url, "", None, {}, "", f"请求没有完成：{exc.__class__.__name__}", "network", started)
            if result.status_code == 429 and not retried_429:
                retried_429 = True
                time.sleep(1.0)
                continue
            if result.error_kind == "too_large":
                return result
            if result.error_kind or result.status_code != 200:
                return result
            if _looks_like_document(result.body) or encoding == "identity":
                return result
        return last_timeout or _finish(url, "", None, {}, "", "请求超时。", "timeout", started)

    def get_bytes(self, url: str, limit: int = 800_000) -> bytes:
        try:
            target = ensure_public(url)
        except (LookupFailed, UnsafeTarget):
            return b""

        self._pace(target)
        try:
            with self._client().stream("GET", target, headers={"User-Agent": USER_AGENT}) as response:
                if response.status_code != 200:
                    return b""
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > limit:
                        return b""
                    chunks.append(chunk)
                return b"".join(chunks)
        except Exception:
            return b""

    def _download(self, url: str, target: str, guard, started: float, encoding: str) -> FetchResult:
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": ACCEPT_HTML,
            "Accept-Encoding": encoding,
        }
        with self._client().stream("GET", target, headers=headers) as response:
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > MAX_BYTES:
                    return _finish(
                        url,
                        str(response.url),
                        response.status_code,
                        _headers(response),
                        "",
                        "响应超过 1.5 MB，已停止读取。",
                        "too_large",
                        started,
                        _redirects(response),
                    )
                chunks.append(chunk)
            body = b"".join(chunks).decode("utf-8", errors="replace")
            return _finish(url, str(response.url), response.status_code, _headers(response), body, "", "", started, _redirects(response))


def _looks_like_document(body: str) -> bool:
    sample = body.lstrip()[:160]
    if not sample:
        return False
    lowered = sample.lower()
    if lowered.startswith(("<!", "<html", "<head", "<?xml", "<urlset", "<sitemapindex", "<rss", "{", "[")):
        return True
    return lowered.startswith("user-agent") or "user-agent:" in lowered[:80]


def _headers(response: httpx.Response) -> dict[str, str]:
    kept = {}
    for key in ("content-type", "x-robots-tag"):
        value = response.headers.get(key)
        if value:
            kept[key] = value[:180]
    return kept


def _redirects(response: httpx.Response) -> list[str]:
    chain = [str(item.url) for item in response.history]
    final = str(response.url)
    if not chain or chain[-1] != final:
        chain.append(final)
    return chain


def _finish(
    url: str,
    final_url: str,
    status_code: int | None,
    headers: dict[str, str],
    body: str,
    error: str,
    error_kind: str,
    started: float,
    redirects: list[str] | None = None,
) -> FetchResult:
    elapsed = int((time.perf_counter() - started) * 1000)
    return FetchResult(url, final_url, status_code, headers, body, error, error_kind, elapsed, list(redirects or []))
