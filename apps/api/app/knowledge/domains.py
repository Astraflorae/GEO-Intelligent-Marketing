"""用公共后缀列表区分注册域名。链接扩展仍只跟随同一主机。"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from publicsuffixlist import PublicSuffixList

_SUFFIXES = PublicSuffixList()
OFFICIAL_LABELS = {"www", "m", "mobile", "wap"}


def hostname(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().rstrip(".")


def registrable_domain(host: str) -> str:
    host = host.lower().rstrip(".")
    if not host:
        return ""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        registered = _SUFFIXES.privatesuffix(host)
        return (registered or "").lower()
    return host


def same_host(left_url: str, right_url: str) -> bool:
    left = hostname(left_url).removeprefix("www.")
    right = hostname(right_url).removeprefix("www.")
    return bool(left) and left == right


def official_host(host: str, registered: str) -> bool:
    if not host or host != registered and not host.endswith("." + registered):
        return False
    if host == registered:
        return True
    label = host[: -(len(registered) + 1)]
    return "." not in label and label in OFFICIAL_LABELS


def accepted_destination(requested: str, final: str) -> bool:
    """同一主机，或官网常见主机之间的规范化跳转。不接受任意子域名。"""
    if not final:
        return True
    if same_host(requested, final):
        return True
    left = hostname(requested)
    right = hostname(final)
    registered = registrable_domain(left)
    if not registered or registered != registrable_domain(right):
        return False
    return official_host(left, registered) and official_host(right, registered)
