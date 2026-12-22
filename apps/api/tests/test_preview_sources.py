"""Selections must keep their merchant, version, freshness and source up to comparison."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event

from app.db import SessionLocal
from app.main import app
from app.models import (CrawledPage, CrawlJob, KnowledgeConflict, KnowledgeItem, KnowledgeLibrary,
                        Merchant, PagePassage)


client = TestClient(app)
BASE = "/api/degeo/preview"
Q = "下午几点起能打 0000-2186415 订晚餐？"
PAGE = "晚餐订位请拨 0000-2186415。晚市十七点半迎客。"
FACT = "晚餐订位专线 0000-2186415 每天下午三点起接听。"
URL = "https://dining.example/hours?token=private#hidden"


def create():
    with SessionLocal() as db:
        merchant = Merchant(name="摘录" + str(uuid4())[:8], site="https://dining.example/", industry="餐饮")
        db.add(merchant)
        db.flush()
        library = KnowledgeLibrary(merchant_id=merchant.id)
        db.add(library)
        db.flush()
        job = CrawlJob(merchant_id=merchant.id, library_id=library.id, requested_url=merchant.site,
                       status="completed")
        db.add(job)
        db.flush()
        page = CrawledPage(job_id=job.id, url=URL, final_url=URL, status="ok")
        db.add(page)
        db.flush()
        passage = PagePassage(library_id=library.id, merchant_id=merchant.id, page_id=page.id, content=PAGE,
                              source_url=URL, evidence=PAGE, content_hash="d" * 64, section_title="订位",
                              source_class="official_site", freshness_status="fresh")
        item = KnowledgeItem(library_id=library.id, content=FACT, kind="contact", review_status="confirmed",
                             trust_status="manual", source_class="manual", freshness_status="fresh", evidence="核实原句")
        db.add_all([passage, item])
        db.commit()
        return merchant.id, item.id, passage.id


def choices(mid, layer="knowledge", **kw):
    response = client.post(BASE + "/sources", json=dict(merchant_id=mid, layer=layer, **kw))
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["layer"] == layer and response.json()["merchant_id"] == mid
    return response.json()


def ref(mid, layer):
    row, = choices(mid, layer)["items"]
    return {k: row[k] for k in ("id", "revision")}


@pytest.fixture
def pair():
    mid, _, _ = create()
    return dict(merchant_id=mid, question=Q, page=PAGE, knowledge=ref(mid, "knowledge"), passage=ref(mid, "site"))


def check(pair, status=200, **kw):
    response = client.post(BASE + "/linked", json={**pair, **kw})
    assert response.status_code == status, response.text
    if status == 200:
        assert response.headers["cache-control"] == "no-store"
    elif status == 409:
        assert "重新选择" in response.text and "private" not in response.text and "2186415" not in response.text
    return response.json()


def test_captured_manual_and_draft_with_no_mutations(pair):
    mid = pair["merchant_id"]
    with SessionLocal() as db:
        engine = db.get_bind()
    statements = []

    def record(_conn, _cursor, statement, *_args):
        statements.append(statement.lstrip().split()[0])

    event.listen(engine, "before_cursor_execute", record)
    try:
        site, = choices(mid, "site")["items"]
        assert site["url"] == "https://dining.example/hours" and site["section"] == "订位"
        assert site["content"] == PAGE and "private" not in str(site)
        original = check(pair)
        assert original["page_origin"] == "captured"
        assert original["knowledge_revision"] == pair["knowledge"]["revision"]
        assert original["passage_revision"] == pair["passage"]["revision"]
        assert original["proposes_change"] and original["verdict"] == "missing_site"
        edited = check(pair, page=PAGE + FACT)
        assert edited["page_origin"] == "draft" and edited["verdict"] == "covered" and not edited["proposes_change"]
        supplied = check(pair, passage=None)
        assert supplied["page_origin"] == "manual" and supplied["passage_revision"] is None
        assert check(pair)["proposes_change"]
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert statements and set(statements) == {"SELECT"}


def test_cannot_supply_fake_content_or_reuse_a_different_merchants_selection(pair):
    mid, _, _ = create()
    for layer, key in (("site", "passage"), ("knowledge", "knowledge")):
        check(pair, 409, **{key: ref(mid, layer)})
        check(pair, 422, **{key: dict(pair[key], content=FACT)})
        check(pair, 409, **{key: dict(pair[key], revision="0"*64)})
        check(pair, 422, **{key: dict(pair[key], revision="bad")})
    check(pair, 422, knowledge=FACT)
    check(pair, 422, review_status="confirmed")
    check(pair, 404, merchant_id=str(uuid4()))
    check(pair, 409, merchant_id=mid)
    assert choices(pair["merchant_id"], "knowledge", search="%")["items"] == []


@pytest.mark.parametrize("change", [
    "pending", "needs_review", "rejected", "changed", "version", "aged", "clock", "unknown", "aging",
    "stale", "conflict", "unlinked_dispute", "long", "empty", "deleted", "class", "evidence", "trust",
])
def test_recheck_selected_knowledge(pair, change):
    with SessionLocal() as db:
        item = db.get(KnowledgeItem, pair["knowledge"]["id"])
        if change in {"pending", "needs_review", "rejected"}:
            item.review_status = change
        elif change in {"stale", "aging", "unknown"}:
            item.freshness_status = change
        elif change == "changed":
            item.content = FACT.replace("三点", "四点")
        elif change == "version":
            item.version += 1
        elif change in {"aged", "clock"}:
            item.extracted_at = datetime.now(timezone.utc) + timedelta(days=-31 if change == "aged" else 1)
        elif change == "class":
            item.source_class = "off_site"
        elif change == "trust":
            item.trust_status = "conflict"
        elif change == "evidence":
            item.evidence = "新说明"
        elif change in {"conflict", "unlinked_dispute"}:
            group = KnowledgeConflict(library_id=item.library_id, item_ids=[item.id], kind="contact")
            db.add(group)
            db.flush()
            if change == "conflict":
                item.conflict_group_id = group.id
        elif change in {"long", "empty"}:
            item.content = "长" * 1501 if change == "long" else "  "
        else:
            db.delete(item)
        db.commit()
    check(pair, 409)
    available = choices(pair["merchant_id"])["items"]
    if change in {"version", "changed", "evidence"}:
        assert available[0]["revision"] != pair["knowledge"]["revision"]
    else:
        assert not available


@pytest.mark.parametrize("change", ["changed", "off_site", "merchant_site", "other_owner", "aged", "url",
                                    "failed", "orphaned", "removed"])
def test_recheck_passage_including_when_using_a_draft(pair, change):
    other, _, _ = create()
    with SessionLocal() as db:
        row = db.get(PagePassage, pair["passage"]["id"])
        if change == "changed":
            row.content += "暂停接听。"
        elif change == "off_site":
            row.source_class = "off_site"
        elif change == "merchant_site":
            db.get(Merchant, pair["merchant_id"]).site = "https://another.example/"
        elif change == "other_owner":
            row.merchant_id = other
        elif change == "aged":
            row.crawled_at = datetime.now(timezone.utc) - timedelta(days=91)
        elif change == "url":
            row.source_url += "1"
        elif change == "failed":
            db.get(CrawledPage, row.page_id).status = "failed"
        elif change == "orphaned":
            row.page_id = None
        else:
            db.delete(row)
        db.commit()
    check(pair, 409, page=PAGE + FACT)


def test_same_origin_cannot_support_a_new_publication_suggestion(pair):
    with SessionLocal() as db:
        item = db.get(KnowledgeItem, pair["knowledge"]["id"])
        site = db.get(PagePassage, pair["passage"]["id"])
        item.page_id, item.source_url = site.page_id, site.source_url
        item.source_class, item.trust_status = "official_site", "extracted"
        db.commit()
    reference = ref(pair["merchant_id"], "knowledge")
    for page in (PAGE, PAGE + "欢迎光临。"):
        review = check(pair, page=page, knowledge=reference)
        assert not review["proposes_change"]
        assert "同源" in review["next_step"]


def test_source_search_and_paging(pair):
    with SessionLocal() as db:
        item = db.get(KnowledgeItem, pair["knowledge"]["id"])
        for i in range(11):
            db.add(KnowledgeItem(library_id=item.library_id, content=f"编号_{i} 100% 订位",
                                 review_status="confirmed", trust_status="manual",
                                 kind="contact", source_class="manual", freshness_status="fresh"))
        db.commit()
    first = choices(pair["merchant_id"], search="100%")
    second = choices(pair["merchant_id"], search="100%", offset=first["next_offset"])
    assert len(first["items"]) == 8 and len(second["items"]) == 3 and second["next_offset"] is None
    assert len({r["id"] for r in first["items"] + second["items"]}) == 11
