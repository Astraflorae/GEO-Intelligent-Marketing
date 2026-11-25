"""把网页正文整理成分块。导航、页脚和备案声明不进入知识库。"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from html.parser import HTMLParser

from sqlalchemy import select
from sqlalchemy.orm import Session

from urllib.parse import urljoin

from app.diagnosis.fetch import SafeFetcher
from app.knowledge.credibility import make_snippet
from app.knowledge.ocr import decorative_image, ocr_enabled, read_image
from app.models import CrawlJob, CrawledPage, PagePassage
from app.retrieval.embedder import embed_passages

SKIP_TAGS = {"script", "style", "noscript", "nav", "footer", "header", "form", "button", "svg"}
VOID_TAGS = {"img", "br", "hr", "input", "meta", "link", "source", "area", "col", "embed", "wbr", "base", "param", "track"}
NOISE = re.compile(r"京ICP|京公网安备|copyright|版权所有|营业执照|all rights reserved|备案号|不支持\s*HTML5|扫一扫", re.I)
NAV_LINE = re.compile(r"^(首页|登录|注册|关于我们|联系我们|招商加盟|新闻中心|加入我们|网站地图)$")
CHUNK_SIZE = 180
CHUNK_OVERLAP = 36


class _Visible(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.skip:
            if tag not in VOID_TAGS:
                self.skip += 1
            return
        attr = {key.lower(): value or "" for key, value in attrs}
        marker = f"{attr.get('class', '')} {attr.get('id', '')}".lower()
        if tag in SKIP_TAGS or any(word in marker for word in ("footer", "navbar", "nav-menu", "breadcrumb", "copyright", "site-nav")):
            self.skip = 1
            return
        if tag in {"h1", "h2", "h3", "h4"}:
            self.parts.append("\n## ")
        elif tag in {"p", "li", "br", "div", "section", "article", "tr", "a"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self.skip:
            self.skip -= 1
            return
        if tag in {"p", "li", "h1", "h2", "h3", "h4", "div", "section", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.skip:
            return
        self.parts.append(data)


def clean_text(html: str) -> str:
    parser = _Visible()
    parser.feed(html)
    parser.close()
    lines: list[str] = []
    seen: set[str] = set()
    for raw in "".join(parser.parts).splitlines():
        line = " ".join(raw.split())
        if len(line) < 8 or NOISE.search(line) or NAV_LINE.match(line):
            continue
        key = line.casefold()
        if key in seen:
            continue
        seen.add(key)
        for part in _separate_chrome(line).split("\n"):
            part = part.strip()
            if len(part) < 8 or NOISE.search(part) or NAV_LINE.match(part):
                continue
            if ("有限公司" in part or "食品安全语录" in part or part.startswith("ESG")) and "。" not in part:
                continue
            lines.append(part)
    return "\n".join(lines)


def _separate_chrome(line: str) -> str:
    return re.sub(r"(有限公司|可持续发展|食品安全语录)", r"\1\n", line)


def chunk_text(text: str) -> list[str]:
    return [content for _section, content in chunk_sections(text)]


def chunk_sections(text: str) -> list[tuple[str, str]]:
    pieces = [part.strip() for part in re.split(r"(?<=[。！？\n])", text) if part.strip()]
    chunks: list[tuple[str, str]] = []
    current = ""
    section = ""
    for piece in pieces:
        heading = piece.lstrip("#").strip() if piece.startswith("##") else ""
        if heading and len(heading) <= 40:
            if current.strip():
                chunks.append((section, current.strip()))
                current = ""
            section = heading
            continue
        if len(current) + len(piece) > CHUNK_SIZE and current:
            chunks.append((section, current.strip()))
            current = current[-CHUNK_OVERLAP:] + piece
        else:
            current += piece
    if current.strip():
        chunks.append((section, current.strip()))
    kept: list[tuple[str, str]] = []
    seen: set[str] = set()
    for heading, chunk in chunks:
        compact = " ".join(chunk.split())
        if len(compact) < 24 or NOISE.search(compact):
            continue
        if compact in seen:
            continue
        seen.add(compact)
        kept.append((heading[:120], compact))
    return kept


def sync_passages(db: Session, job: CrawlJob, page: CrawledPage, text: str) -> None:
    sections = chunk_sections(text)
    if not sections:
        return
    chunks = [content for _heading, content in sections]
    vectors = embed_passages(chunks)
    now = datetime.now(UTC)
    fresh: set[str] = set()
    for (heading, content), vector in zip(sections, vectors, strict=True):
        digest = hashlib.sha256(" ".join(content.split()).encode("utf-8")).hexdigest()
        fresh.add(digest)
        existing = db.scalar(select(PagePassage).where(PagePassage.library_id == job.library_id, PagePassage.content_hash == digest))
        if existing is not None:
            existing.crawled_at = now
            existing.page_id = page.id
            existing.merchant_id = job.merchant_id
            existing.section_title = heading[:120]
            if vector:
                existing.embedding = vector
            if _prefer(page.final_url or page.url, existing.source_url):
                existing.source_url = (page.final_url or page.url)[:500]
                existing.evidence = content
                existing.snippet = make_snippet(existing.content)
            continue
        db.add(
            PagePassage(
                library_id=job.library_id,
                merchant_id=job.merchant_id,
                page_id=page.id,
                source_url=(page.final_url or page.url)[:500],
                content=content,
                evidence=content,
                content_hash=digest,
                embedding=vector,
                crawled_at=now,
                snippet=make_snippet(content),
                section_title=heading[:120],
            )
        )
    source = (page.final_url or page.url)[:500].rstrip("/")
    stale = [
        row
        for row in db.scalars(select(PagePassage).where(PagePassage.library_id == job.library_id, PagePassage.content_hash.not_in(fresh))).all()
        if row.id and (row.page_id == page.id or (row.source_url or "").rstrip("/") == source) and not (row.image_url or "")
    ]
    for row in stale:
        db.delete(row)


IMG_ATTR = re.compile(r"<img\b([^>]*)>", re.I)
ATTR = re.compile(r'([a-zA-Z:-]+)=["\']([^"\']*)["\']')


def sync_ocr_passages(db: Session, job: CrawlJob, page: CrawledPage, html: str, page_url: str, fetcher: SafeFetcher | None = None) -> None:
    if not ocr_enabled() or not html:
        return
    active = fetcher or SafeFetcher()
    now = datetime.now(UTC)
    seen: set[str] = set()
    used = 0
    for raw in IMG_ATTR.finditer(html):
        attrs = {key.lower(): value for key, value in ATTR.findall(raw.group(1))}
        src = attrs.get("src") or attrs.get("data-src") or ""
        if not src or src in seen:
            continue
        seen.add(src)
        css = f"{attrs.get('class', '')} {attrs.get('id', '')}"
        if decorative_image(src, attrs.get("alt", ""), css, attrs.get("width", ""), attrs.get("height", "")):
            continue
        absolute = urljoin(page_url, src)
        if absolute.startswith("data:"):
            continue
        data = active.get_bytes(absolute)
        lines = read_image(data)
        if not lines:
            continue
        text = " ".join(line for line, _conf in lines if line)
        if len(text) < 4:
            continue
        confidence = sum(conf for _line, conf in lines) / max(len(lines), 1)
        digest = hashlib.sha256(f"ocr:{absolute}:{text}".encode("utf-8")).hexdigest()
        evidence = f"OCR {absolute} confidence={confidence:.2f}"
        vectors = embed_passages([text])
        existing = db.scalar(select(PagePassage).where(PagePassage.library_id == job.library_id, PagePassage.content_hash == digest))
        if existing is not None:
            existing.crawled_at = now
            existing.page_id = page.id
            existing.image_url = absolute[:500]
            existing.ocr_confidence = confidence
            existing.evidence = evidence
            continue
        db.add(
            PagePassage(
                library_id=job.library_id,
                merchant_id=job.merchant_id,
                page_id=page.id,
                source_url=(page.final_url or page.url or page_url)[:500],
                image_url=absolute[:500],
                ocr_confidence=confidence,
                content=text[:500],
                evidence=evidence[:500],
                content_hash=digest,
                embedding=vectors[0] if vectors else None,
                crawled_at=now,
                snippet=make_snippet(text),
            )
        )
        used += 1
        if used >= 6:
            break


def _prefer(new_url: str, old_url: str) -> bool:
    new_rank = 0 if any(word in new_url.lower() for word in ("about", "brand", "story", "franchise", "join", "history")) else 1
    old_rank = 0 if any(word in old_url.lower() for word in ("about", "brand", "story", "franchise", "join", "history")) else 1
    return new_rank < old_rank
