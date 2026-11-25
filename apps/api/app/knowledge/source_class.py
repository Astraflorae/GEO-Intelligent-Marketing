"""判定条目来源是否官网。不调用网络。"""

from __future__ import annotations

from app.knowledge.domains import accepted_destination, hostname, registrable_domain


def classify_source(*, merchant_site: str, source_url: str, trust_status: str, page_id: str | None) -> str:
    if trust_status == "manual":
        return "manual"
    site = (merchant_site or "").strip()
    url = (source_url or "").strip()
    if not url or not site:
        return "unknown"
    if accepted_destination(site, url):
        return "official_site"
    left = hostname(site)
    right = hostname(url)
    registered = registrable_domain(left)
    if registered and registered == registrable_domain(right):
        return "same_brand_host"
    if right:
        return "off_site"
    return "unknown"
