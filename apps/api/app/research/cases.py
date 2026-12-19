"""Read-only BM25 replays of attributed Chinese summaries, without a business database."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, model_validator

from app.research.bm25 import BM25Index, Config, Page, tokenize

router = APIRouter(prefix="/research/cases", tags=["research"])
DATA = Path(__file__).resolve().parents[4] / "research/datasets/open_examples_v1/cases.json"


class Case(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", str_min_length=1)
    id: str
    industry: Literal["餐饮", "无线鼠标"]
    merchant: str
    title: str
    question: str
    source_title: str
    source_url: str
    source_author: str
    license_url: Literal["https://creativecommons.org/licenses/by-sa/4.0/"] = "https://creativecommons.org/licenses/by-sa/4.0/"
    original: str
    candidate: str
    evidence: str
    limitation: str
    action: Literal["edit", "keep"]
    reason: str

    @model_validator(mode="after")
    def consistency(self):
        if (self.action == "keep") != (self.original == self.candidate):
            raise ValueError("case action and text change disagree")
        parsed = urlsplit(self.source_url)
        if (parsed.scheme != "https" or parsed.netloc not in {"en.wikipedia.org", "en.wikivoyage.org"}
                or "oldid=" not in parsed.query):
            raise ValueError("expected a pinned Wikimedia text revision")
        return self


@lru_cache(maxsize=1)
def cases() -> tuple[Case, ...]:
    rows = tuple(Case.model_validate(item) for item in json.loads(DATA.read_text(encoding="utf-8")))
    if not rows or len(set(item.id for item in rows)) != len(rows):
        raise ValueError("invalid or duplicate case identifier")
    return rows


class ReplayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal["original", "candidate"]


@router.get("")
def list_cases() -> dict[str, tuple[Case, ...]]:
    return {"cases": cases()}


@router.post("/{case_id}/replay")
def replay(case_id: str, payload: ReplayIn) -> dict:
    target = next((row for row in cases() if row.id == case_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="找不到该公开案例。")
    pool = {row.id: row for row in cases() if row.industry == target.industry}
    # The two dining entries have the same reference article. Each local
    # summary has its own stable ID and a distinct, non-fetchable document URL.
    pages = [
        Page(row.id, f"https://summaries.test/{row.id}",
             row.candidate if row.id == case_id and payload.version == "candidate" else row.original)
        for row in pool.values()
    ]
    page = next(p for p in pages if p.document_id == case_id)
    index = BM25Index(pages, Config())
    hits = index.search(target.question)
    shared = set(tokenize(target.question)).intersection(tokenize(page.text))
    return {
        "version": payload.version, "pool_size": len(pool), "page_hash": page.version_hash,
        "index_hash": index.index_hash,
        "rank": next((h.rank for h in hits if h.document_id == case_id), None),
        "matched_terms": sorted(word for word in shared if len(word) > 1),
        "ranking": [{"title": pool[h.document_id].title, "rank": h.rank} for h in hits],
    }
