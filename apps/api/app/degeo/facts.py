"""Type-specific fact support. Theme-related lexical match is not a fact.

Phone / price / year / hours / address / products / franchise checks run on
the evidence excerpt, not on the dual-match score.
"""

from __future__ import annotations

import re

from app.degeo.scenes import Scene

PHONE_RE = re.compile(
    r"(?:400[-\s]?\d{3}[-\s]?\d{3,4}|800[-\s]?\d{3}[-\s]?\d{4}|1[3-9]\d{9}|0\d{2,3}-?\d{7,8}|\d{3,4}[-\s]\d{7,8})"
)
PRICE_RE = re.compile(r"(?:¥|￥|RMB|\$)\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*元|[一二三四五六七八九十百千万两]+\s*元")
YEAR_RE = re.compile(r"(?:19|20)\d{2}\s*年|(?:创立|成立|创办|始创).{0,8}(?:19|20)\d{2}")
HOURS_RE = re.compile(r"\d{1,2}\s*[:：点]\s*\d{0,2}\s*[-~—至到]\s*\d{1,2}\s*[:：点]\s*\d{0,2}|营业时间")
ADDRESS_RE = re.compile(r"[省市县区].{0,24}[路街道号巷镇乡]|位于.{2,24}")
PRODUCT_NAME_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]{2,12}(?:插座|开关|转换器|数据线|充电器|茶|饮|套餐|系列|插座)")
FRANCHISE_RE = re.compile(r"加盟|招商|合作政策|加盟费|特许")

_GENERIC_PRODUCT_CUES = ("产品", "系列", "型号", "品类", "插座", "开关", "茶饮", "商品")


def fact_hits(kind: str, text: str) -> list[str]:
    blob = text or ""
    if kind == "contact":
        return [match.group(0) for match in PHONE_RE.finditer(blob)]
    if kind == "price":
        return [match.group(0) for match in PRICE_RE.finditer(blob)]
    if kind == "history":
        return [match.group(0) for match in YEAR_RE.finditer(blob)]
    if kind == "hours":
        return [match.group(0) for match in HOURS_RE.finditer(blob)]
    if kind == "address":
        return [match.group(0) for match in ADDRESS_RE.finditer(blob)]
    if kind == "franchise":
        return [match.group(0) for match in FRANCHISE_RE.finditer(blob)]
    if kind == "products":
        names = [match.group(0) for match in PRODUCT_NAME_RE.finditer(blob)]
        if names:
            return names[:6]
        if any(cue in blob for cue in _GENERIC_PRODUCT_CUES) and "热线" not in blob and "客服" not in blob:
            return ["产品列举"]
        return []
    return []


def fact_supported(kind: str, text: str) -> bool:
    if not kind or kind == "other":
        return bool((text or "").strip())
    return bool(fact_hits(kind, text))


def scene_fact_supported(scene: Scene, text: str) -> bool:
    if not scene.requires_fact:
        return bool((text or "").strip()) and len((text or "").strip()) >= 8
    return fact_supported(scene.kind, text)


def excerpt_window(text: str, limit: int = 180) -> str:
    return " ".join((text or "").split())[:limit]
