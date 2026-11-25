"""从 HTML 里取出诊断要用的可见信息和结构化数据。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from app.diagnosis.fetch import FetchResult

UNIT_LIMIT = 200_000


@dataclass
class PageFacts:
    title: str = ""
    description: str = ""
    robots_meta: str = ""
    h1: list[str] = field(default_factory=list)
    h2: list[str] = field(default_factory=list)
    types: list[str] = field(default_factory=list)
    rich: bool = False
    schema_count: int = 0
    schema_error: str = ""
    text: str = ""
    units: int = 0
    has_list_or_table: bool = False
    has_number: bool = False
    is_html: bool = False


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.description = ""
        self.robots = ""
        self.h1: list[str] = []
        self.h2: list[str] = []
        self.ld: list[str] = []
        self.lists = False
        self.text_parts: list[str] = []
        self.text_length = 0
        self.skip = 0
        self.capture: str | None = None
        self.buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {key.lower(): value or "" for key, value in attrs}
        if tag in {"script", "style", "noscript"}:
            if tag == "script" and "ld+json" in attr.get("type", "").lower():
                self.capture = "ld"
                self.buffer = []
            else:
                self.skip += 1
            return
        if self.skip:
            return
        if tag == "meta":
            name = attr.get("name", "").lower()
            if name == "description" and not self.description:
                self.description = " ".join(attr.get("content", "").split())
            if name == "robots" and not self.robots:
                self.robots = attr.get("content", "").strip()
        if tag in {"ul", "ol", "table"}:
            self.lists = True
        if tag in {"title", "h1", "h2"}:
            self.capture = tag
            self.buffer = []

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"}:
            if self.capture == "ld" and tag == "script":
                self.ld.append("".join(self.buffer))
                self.capture = None
            elif self.skip:
                self.skip = max(0, self.skip - 1)
            return
        if self.capture == tag:
            text = " ".join("".join(self.buffer).split())
            if tag == "title" and text:
                self.title_parts.append(text)
            elif tag == "h1" and text and len(self.h1) < 8:
                self.h1.append(text)
            elif tag == "h2" and text and len(self.h2) < 12:
                self.h2.append(text)
            self.capture = None

    def handle_data(self, data: str) -> None:
        if self.capture == "ld":
            self.buffer.append(data)
            return
        if self.skip:
            return
        if self.capture:
            self.buffer.append(data)
        if self.text_length < UNIT_LIMIT:
            self.text_parts.append(data)
            self.text_length += len(data)


def content_units(text: str) -> int:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    words = len(re.findall(r"[A-Za-z0-9]+", text))
    return cjk + words


def readable_excerpt(text: str, limit: int = 180) -> str:
    """摘录尽量落在完整句子上，避免只留下导航。"""
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    anchored = re.search(r"[\u4e00-\u9fff]{2,}.{0,24}\d{4}.{0,80}", compact)
    if anchored:
        start = max(0, anchored.start() - 8)
        return compact[start : start + limit]
    sentence = re.search(r"[\u4e00-\u9fff][^。]{24,120}。", compact)
    if sentence:
        start = max(0, sentence.start() - 8)
        return compact[start : start + limit]
    return compact[:limit]


def looks_like_html(page: FetchResult) -> bool:
    kind = page.headers.get("content-type", "").lower()
    if "html" in kind:
        return True
    if kind and "html" not in kind and "xml" not in kind:
        return False
    sample = page.body.lstrip()[:200].lower()
    return sample.startswith("<!doctype html") or sample.startswith("<html") or "<head" in sample or "<body" in sample


def _types_of(node: object, found: list[dict[str, object]]) -> None:
    if isinstance(node, list):
        for item in node:
            _types_of(item, found)
        return
    if not isinstance(node, dict):
        return
    graph = node.get("@graph")
    if isinstance(graph, list):
        _types_of(graph, found)
    if "@type" in node:
        found.append(node)


def extract_page(page: FetchResult) -> PageFacts:
    facts = PageFacts(is_html=looks_like_html(page))
    if not facts.is_html or not page.body:
        return facts
    collector = _Collector()
    collector.feed(page.body)
    collector.close()
    facts.title = collector.title_parts[0] if collector.title_parts else ""
    facts.description = collector.description
    facts.robots_meta = collector.robots
    facts.h1 = collector.h1
    facts.h2 = collector.h2
    facts.has_list_or_table = collector.lists
    facts.text = " ".join("".join(collector.text_parts).split())
    facts.units = content_units(facts.text)
    facts.has_number = bool(re.search(r"\d", facts.text))
    nodes: list[dict[str, object]] = []
    errors: list[str] = []
    for raw in collector.ld:
        try:
            _types_of(json.loads(raw), nodes)
        except json.JSONDecodeError:
            errors.append("有一段 JSON-LD 无法解析")
    names: list[str] = []
    rich = False
    for node in nodes:
        raw_type = node.get("@type")
        values = raw_type if isinstance(raw_type, list) else [raw_type]
        for value in values:
            if isinstance(value, str) and value not in names:
                names.append(value)
        useful = [key for key in node if key not in {"@context", "@type"}]
        if len(useful) >= 4:
            rich = True
    facts.types = names[:12]
    facts.schema_count = len(nodes)
    facts.rich = rich
    facts.schema_error = "；".join(errors[:3])
    return facts
