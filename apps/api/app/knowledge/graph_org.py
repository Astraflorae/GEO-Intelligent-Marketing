"""知识图组织：页面标签与知识分类树。不发明实体语义边。"""

from __future__ import annotations

import re
from collections import defaultdict
from urllib.parse import unquote, urlparse

from app.knowledge.extract_info import _clean, _entity_key, is_nav_junk
from app.knowledge.limits import KINDS

KIND_TITLE = {key: title for key, title in KINDS}
ENTITY_CAP_PER_KIND = 80
EVIDENCE_CAP = 8


def url_path_label(url: str) -> str:
    parsed = urlparse(url or "")
    parts = [unquote(part) for part in parsed.path.split("/") if part and part.lower() not in {"index.html", "index.php", "index.htm"}]
    if parts:
        last = parts[-1]
        last = re.sub(r"\.(html?|php|aspx)$", "", last, flags=re.I)
        last = last.replace("-", " ").replace("_", " ").strip()
        return last[:40] if last else ""
    host = (parsed.netloc or "").split(":")[0]
    return host[:40]


def page_display_label(url: str, title: str, merchant_name: str, used: dict[str, int] | None = None) -> str:
    path = url_path_label(url)
    merchant = _clean(merchant_name)
    raw = _clean(title)
    generic = raw.casefold() in {merchant.casefold(), "首页", "home", "index"} or not raw
    if generic:
        label = path or "未知页面"
    else:
        label = raw
    bag = used if used is not None else {}
    key = label.casefold()
    bag[key] = bag.get(key, 0) + 1
    if bag[key] > 1:
        extra = path or url[:40] or "未知页面"
        if extra.casefold() != key:
            label = f"{label} · {extra}"
        else:
            label = f"{label} · {bag[key]}"
    return label[:48]


def keep_item_for_graph(kind: str, content: str, section_title: str = "") -> bool:
    text = _clean(content)
    if not text:
        return False
    if kind == "products" and is_nav_junk(text, section_title):
        return False
    if kind == "introduction" and len(text) < 8:
        return False
    return True


def summarize_content(content: str, kind: str) -> str:
    text = _clean(content)
    if kind in {"contact", "hours", "address", "brand_name", "industry"}:
        return text[:48]
    if kind == "products":
        return text[:36]
    return text[:40]


def category_for(kind: str, section_title: str) -> tuple[str, str]:
    section = _clean(section_title)
    if section and not is_nav_junk(section) and not GENERIC_HEADING(section):
        return f"section:{section}", section
    title = KIND_TITLE.get(kind, kind)
    return f"kind:{kind}", title


def GENERIC_HEADING(section: str) -> bool:
    return bool(re.match(r"^(div|span|section|article)$", section, re.I))


def aggregate_entities(rows: list[object]) -> tuple[list[dict], list[dict]]:
    """从真实条目汇总分类与实体。同实体保留全部证据，不编造关系。"""
    buckets: dict[tuple[str, str], list[object]] = defaultdict(list)
    cat_counts: dict[str, dict[str, int | str]] = {}
    for row in rows:
        kind = str(getattr(row, "kind", "") or "")
        content = str(getattr(row, "content", "") or "")
        section = str(getattr(row, "section_title", "") or "")
        if not keep_item_for_graph(kind, content, section):
            continue
        cat_key, cat_title = category_for(kind, section)
        key = str(getattr(row, "entity_key", "") or "") or _entity_key(content)
        buckets[(kind, key)].append(row)
        slot = cat_counts.setdefault(cat_key, {"key": cat_key, "title": cat_title, "count": 0, "kind": kind})
        slot["count"] = int(slot["count"]) + 1
    categories = sorted(
        [{"key": str(v["key"]), "title": str(v["title"]), "count": int(v["count"]), "kind": str(v["kind"])} for v in cat_counts.values()],
        key=lambda item: (-item["count"], item["title"]),
    )
    entities: list[dict] = []
    for (kind, key), group in buckets.items():
        group = sorted(group, key=lambda item: int(getattr(item, "credibility_score", 0) or 0), reverse=True)
        primary = group[0]
        cat_key, _cat_title = category_for(kind, str(getattr(primary, "section_title", "") or ""))
        label = summarize_content(str(getattr(primary, "content", "") or ""), kind)
        evidence = []
        seen_ev: set[str] = set()
        scores: list[int] = []
        for item in group:
            scores.append(int(getattr(item, "credibility_score", 0) or 0))
            snippet = _clean(str(getattr(item, "evidence", "") or getattr(item, "content", "") or ""))[:160]
            url = str(getattr(item, "source_url", "") or "")
            sig = f"{url}|{snippet}"
            if sig in seen_ev:
                continue
            seen_ev.add(sig)
            evidence.append(
                {
                    "item_id": str(getattr(item, "id", "")),
                    "snippet": snippet,
                    "source_url": url,
                    "credibility": int(getattr(item, "credibility_score", 0) or 0),
                    "section_title": str(getattr(item, "section_title", "") or ""),
                    "content": _clean(str(getattr(item, "content", "") or ""))[:240],
                }
            )
            if len(evidence) >= EVIDENCE_CAP:
                break
        entities.append(
            {
                "id": f"{cat_key}|{kind}:{key or _entity_key(label)}",
                "category_key": cat_key,
                "kind": kind,
                "kind_label": KIND_TITLE.get(kind, kind),
                "label": label,
                "entity_key": key,
                "count": len(group),
                "credibility": int(sum(scores) / max(1, len(scores))),
                "evidence": evidence,
            }
        )
    entities.sort(key=lambda item: (-item["count"], item["kind"], item["label"]))
    trimmed: list[dict] = []
    per_cat: dict[str, int] = defaultdict(int)
    for entity in entities:
        cat = str(entity["category_key"])
        if per_cat[cat] >= ENTITY_CAP_PER_KIND:
            continue
        per_cat[cat] += 1
        trimmed.append(entity)
    return categories, trimmed
