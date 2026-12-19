from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import (
    ClaimReview, KnowledgeConflict, KnowledgeItem, KnowledgeLibrary, Merchant, MonitorBatch, MonitorRun,
)

client = TestClient(app)
URL = "/api/monitoring/claims"
CITED = "https://shop.test/hours"
SEARCH_ONLY = "https://shop.test/search"
ANSWER = "🥣 甲店周末营业到 20:30。甲店没有餐椅。"
QUOTE = "甲店周末营业到 20:30"


def read(mid, **kwargs):
    response = client.get(URL, params={"merchant_id": mid, **kwargs})
    assert response.status_code == 200, response.text
    return response.json()


def submit(payload, status=201, **changes):
    result = client.post(URL, json={**payload, **changes})
    assert result.status_code == status, result.text
    return result.json()


@pytest.fixture
def sample():
    return sample_factory()


def sample_factory():
    with SessionLocal() as db:
        mid = str(uuid4())
        db.add(Merchant(id=mid, name="核查测试" + mid[:8], site="https://shop.test", industry="餐饮"))
        db.flush()
        lib, batch = KnowledgeLibrary(merchant_id=mid), MonitorBatch(merchant_id=mid, status="completed")
        db.add_all([lib, batch])
        db.flush()
        for status, trust, age in [("confirmed", "manual", 0), ("pending", "manual", 0),
                                   ("confirmed", "conflict", 0), ("confirmed", "manual", 160)]:
            db.add(KnowledgeItem(library_id=lib.id, content="周末营业至20:30", review_status=status,
                                 trust_status=trust, kind="hours", extracted_at=datetime.now(timezone.utc) - timedelta(days=age)))
        base = dict(merchant_id=mid, batch_id=batch.id, web_search=True, status="succeeded", search_executed=True,
                    platform="unit", prompt_text="几点关门？", answer=ANSWER, search_sources=[{"url": SEARCH_ONLY}],
                    cited_urls=[CITED, CITED, "javascript:void(0)", "https://a:p@b.co", "https://[", "https://shop.test/"])
        for variant in [{}, {"status": "failed"}, {"web_search": False}, {"search_executed": False},
                        {"request_id": "fake"}, {"answer": "\n \t"}, {"evidence": {"adapter": {"raw": {"fake_provider": True}}}}]:
            db.add(MonitorRun(**{**base, **variant}))
        db.commit()
    state = read(mid)
    assert len(state["references"]) == 1
    assert state["summary"]["coverage"] == {"n": 0, "d": 1, "rate": 0}
    assert state["summary"]["accuracy"]["rate"] is state["summary"]["support"]["rate"] is None
    run = state["current"]
    assert run["urls"] == [CITED, "https://shop.test/"]
    return dict(merchant_id=mid, run_id=run["id"], run_hash=run["run_hash"], revision=0, quote=QUOTE,
                reference=state["references"][0]["key"], fact="correct", period_checked=True,
                reason="对照同一门店营业时间", reviewer="A01",
                citations=[dict(url=CITED, verdict="irrelevant", locator="第 2 段仅提到停车场")])


def test_independent_outcomes_revisions_and_withdrawal(sample):
    mid = sample["merchant_id"]
    submit(sample)
    first = read(mid)
    assert first["current"]["answer"] == ANSWER
    assert first["summary"]["accuracy"]["rate"] == 1 and first["summary"]["support"]["rate"] == 0
    submit(sample, 409)
    submit(sample, revision=1, fact="unknown", reference=None, quote="甲店没有餐椅", citations=[])
    assert read(mid)["summary"]["no_citation"] == 1
    submit(sample, revision=2, fact="incorrect", citations=[
        dict(url=CITED, verdict="supported", locator="页面写了旧营业时间"),
        dict(url="https://shop.test/", verdict="unknown", locator="链接失效"),
    ])
    result = read(mid)
    assert result["summary"]["claims"] == 2
    assert result["summary"]["support"] == {"n": 1, "d": 1, "rate": 1}
    assert result["summary"]["accuracy"] == {"n": 0, "d": 1, "rate": 0}
    assert result["summary"]["citations"]["unknown"] == 1
    assert result["summary"]["facts"]["unknown"] == 1
    assert result["current"]["history"][-1]["state"] == "superseded"
    submit(sample, revision=3, reference=None, fact="withdrawn", citations=[])
    submit(sample, 422, revision=4, reference=None, fact="withdrawn", citations=[])
    result = read(mid)
    assert result["summary"]["claims"] == 1 and result["summary"]["support"]["rate"] is None
    assert result["summary"]["accuracy"]["rate"] is None
    assert len(result["current"]["history"]) == 4


@pytest.mark.parametrize("change", [
    dict(quote="甲店"), dict(quote="周末营业到凌晨"), dict(reference=None), dict(fact="withdrawn"),
    dict(reviewer="  "), dict(reason="\x00不能保存"), dict(fact="likely"), dict(revision=False),
    dict(period_checked=False), dict(period_checked="true"),
    dict(citations=[dict(url=SEARCH_ONLY, verdict="supported", locator="页面开头")]),
    dict(citations=[dict(url=CITED, verdict="supported", locator="   ")]),
    dict(citations=[dict(url=CITED, verdict="supported", locator="页面开头")] * 2),
])
def test_invalid_assessments(sample, change):
    submit(sample, 422, **change)
    assert read(sample["merchant_id"])["current"]["history"] == []


def test_overlap_and_concurrent_submission(sample):
    with ThreadPoolExecutor(2) as workers:
        assert sorted(workers.map(lambda _: client.post(URL, json=sample).status_code, range(2))) == [201, 409]
    submit(sample, 422, revision=1, quote="周末营业到")
    assert read(sample["merchant_id"])["summary"]["claims"] == 1


@pytest.mark.parametrize("mutation", ["edit", "revoke", "stale", "drop", "conflict", "answer", "urls"])
def test_invalidates_old_reviews(sample, mutation):
    submit(sample)
    mid = sample["merchant_id"]
    original = read(mid)["references"][0]
    with SessionLocal() as db:
        item = db.get(KnowledgeItem, original["id"])
        run = db.get(MonitorRun, sample["run_id"])
        if mutation == "edit":
            item.content += "，周日除外"
        elif mutation == "revoke":
            item.review_status = "pending"
        elif mutation == "drop":
            db.delete(item)
        elif mutation == "stale":
            item.extracted_at -= timedelta(days=120)
        elif mutation == "conflict":
            db.add(KnowledgeConflict(library_id=item.library_id, kind=item.kind, item_ids=[item.id]))
        elif mutation == "answer":
            run.answer += "未核实。"
        else:
            run.cited_urls = []
        db.commit()
    result = read(mid)
    assert result["summary"]["stale"] == 1 and result["summary"]["claims"] == 0
    assert result["current"]["history"][0]["state"] == "stale"
    submit(sample, 409, revision=1)


def test_wrong_merchant_and_cascading_deletion(sample):
    other = sample_factory()
    submit(sample, 404, merchant_id=other["merchant_id"])
    submit(sample, 409, reference=other["reference"])
    assert client.get(URL, params={"merchant_id": other["merchant_id"], "run_id": sample["run_id"]}).status_code == 404
    submit(sample)
    with SessionLocal() as db:
        db.delete(db.get(MonitorRun, sample["run_id"]))
        db.commit()
        assert not db.scalar(select(ClaimReview).where(ClaimReview.run_id == sample["run_id"]))
    assert read(sample["merchant_id"])["summary"]["coverage"]["rate"] is None
    assert read(sample["merchant_id"])["references"] == []


def test_stale_overlap_cannot_become_double_counted_after_resolution(sample):
    submit(sample)
    mid = sample["merchant_id"]
    with SessionLocal() as db:
        item = db.get(KnowledgeItem, read(mid)["references"][0]["id"])
        conflict = KnowledgeConflict(library_id=item.library_id, kind=item.kind, item_ids=[item.id])
        db.add(conflict)
        db.commit()
        assert read(mid)["summary"]["stale"] == 1
        submit(sample, 422, revision=1, fact="unknown", reference=None, quote="周末营业到")
        conflict.resolved_at = datetime.now(timezone.utc)
        db.commit()
    assert read(mid)["summary"]["claims"] == 1


def test_actual_marker_order_and_sensitive_parameters(sample):
    protected = CITED + "?temporary=private-value#token"
    with SessionLocal() as db:
        run = db.get(MonitorRun, sample["run_id"])
        run.cited_urls = [protected, CITED]
        run.search_sources = [{"index": 1, "url": CITED}, {"index": 2, "url": SEARCH_ONLY}, {"index": 3, "url": protected}]
        run.answer = "甲店周末营业到 20:30[ref_3]，甲店没有餐椅[1]。"
        db.commit()
    current = read(sample["merchant_id"])["current"]
    assert "private-value" not in str(current)
    masked, direct = current["urls"]
    assert current["markers"] == {masked: ["[ref_3]"], direct: ["[1]"]}
    submit(sample, 422, run_hash=current["run_hash"], citations=[{**sample["citations"][0], "url": protected}])
    submit(sample, run_hash=current["run_hash"], citations=[{**sample["citations"][0], "url": masked}])
    assert "private-value" not in str(read(sample["merchant_id"]))
