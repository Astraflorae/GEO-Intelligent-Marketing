"""Read-only BM25 replays of attributed Chinese summaries, without a business database."""

import json
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, model_validator

from app.research.bm25 import BM25Index, Config, Page, tokenize
from app.research import case_questions as qa

router = APIRouter(prefix="/research/cases", tags=["research"])
DATA = Path(__file__).resolve().parents[4] / "research/datasets/open_examples_v1/cases.json"
RECORD = DATA.with_name("case_answers.json")
RUN_HASH = qa.RUN_HASH

# Development observations on this frozen run. Never sent to the model or
# counted as human judgements. Keyed by case and wording, not source number.
OBSERVATIONS = {
    "qing-dumplings": (
        "两版都答出了店名和门牌。候选版补全了城区，地址仍需向商家核实。",
        "两版都找到了目标门牌。原版中唯一的方括号角标指向另一家店。"),
    "seafood-branches": (
        "模型把条目中的营业时段当成了最后点餐时间。两家店共用一条记录，无法据此确认今晚九点还接单。",
        "回答复述了两个地址和营业时段，仍缺人民路店今晚最后接单的依据。"),
    "arc-touch-bt": (
        "前后都提到了蓝牙。仅替换文字时，模型还复述了另一款鼠标的无线连接信息。可点开角标核对型号。",
        "虽然目标文字有变化，两次回答都明确给出了蓝牙连接，措辞相同。"),
    "magic-mouse-gen1": (
        "原版把 M185 的一节 AA 套给了初代 Magic Mouse。仅改文字时错误仍在，仅调顺序时答出了两节 AA。顺序变化也改变了来源编号。",
        "两次都答出了两节 AA 和蓝牙。原版使用了不带方括号的编号，无法按本次规则识别为角标。"),
    "m185": (
        "同一回答中既说无法确认，又说支持蓝牙。目标摘要只写了 RF，其他型号的蓝牙信息不能用来补全这款鼠标。",
        "回答罗列了三款鼠标的参数。M185 的 RF 字段不足以确认或排除蓝牙直连。"),
}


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


@lru_cache(maxsize=1)
def recorded_answers() -> dict:
    packet = qa.verify(json.loads(RECORD.read_text(encoding="utf8")))
    qa.require(packet["run_hash"] == RUN_HASH, "unknown run")
    rows = [case.model_dump(exclude_unset=True) for case in cases()]
    qa.require(qa.digest(rows) == packet["plan"]["corpus_hash"], "summary drift")
    views = {}
    for case in cases():
        view = qa.view(packet, case.id, rows)
        for group, note in zip(view["questions"], OBSERVATIONS[case.id], strict=True):
            group["observation"] = note
        views[case.id] = view
    return views


@router.get("/{case_id}/answers")
def answers(case_id: str) -> dict:
    if not any(row.id == case_id for row in cases()):
        raise HTTPException(status_code=404, detail="找不到该公开案例。")
    try:
        original = recorded_answers()[case_id]
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=503, detail="本地回答记录缺失或与资料版本不符。") from None
    try:
        from app.research import case_order_api
        view = case_order_api.enrich(case_id, original)
    except (ImportError, OSError, LookupError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        # This supplemental experiment is optional. Never attach partial labels
        # or hide the independently verified historical answers on a bad join.
        view = original
    return deepcopy(view)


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
