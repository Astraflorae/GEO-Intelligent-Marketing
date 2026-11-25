"""把网页正文整理成分块。导航、页脚和备案声明不进入知识库。"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from html.parser import HTMLParser

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.knowledge.credibility import make_snippet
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
        if tag in {"p", "li", "h1", "h2", "h3", "h4", "br", "div", "section", "article", "tr", "a"}:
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
    pieces = [part.strip() for part in re.split(r"(?<=[。！？\n])", text) if part.strip()]
    chunks: list[str] = []
    current = ""
    for piece in pieces:
        if len(current) + len(piece) > CHUNK_SIZE and current:
            chunks.append(current.strip())
            current = current[-CHUNK_OVERLAP:] + piece
        else:
            current += piece
    if current.strip():
        chunks.append(current.strip())
    kept: list[str] = []
    for chunk in chunks:
        compact = " ".join(chunk.split())
        if len(compact) < 24 or NOISE.search(compact):
            continue
        if compact not in kept:
            kept.append(compact)
    return kept


def sync_passages(db: Session, job: CrawlJob, page: CrawledPage, text: str) -> None:
    chunks = chunk_text(text)
    if not chunks:
        return
    vectors = embed_passages(chunks)
    now = datetime.now(UTC)
    fresh: set[str] = set()
    for content, vector in zip(chunks, vectors, strict=True):
        digest = hashlib.sha256(" ".join(content.split()).encode("utf-8")).hexdigest()
        fresh.add(digest)
        existing = db.scalar(select(PagePassage).where(PagePassage.library_id == job.library_id, PagePassage.content_hash == digest))
        if existing is not None:
            existing.crawled_at = now
            existing.page_id = page.id
            existing.merchant_id = job.merchant_id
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
            )
        )
    source = (page.final_url or page.url)[:500].rstrip("/")
    stale = [
        row
        for row in db.scalars(select(PagePassage).where(PagePassage.library_id == job.library_id, PagePassage.content_hash.not_in(fresh))).all()
        if row.id and (row.page_id == page.id or (row.source_url or "").rstrip("/") == source)
    ]
    for row in stale:
        db.delete(row)


def _prefer(new_url: str, old_url: str) -> bool:
    new_rank = 0 if any(word in new_url.lower() for word in ("about", "brand", "story", "franchise", "join", "history")) else 1
    old_rank = 0 if any(word in old_url.lower() for word in ("about", "brand", "story", "franchise", "join", "history")) else 1
    return new_rank < old_rank
