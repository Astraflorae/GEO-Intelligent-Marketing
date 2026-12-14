"""V8.0 local-acceptance fixes. Isolated fixtures only — never the user's real DB."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.degeo.actions import instantiate
from app.degeo.jobs import _questions_for_job
from app.degeo.judge import classify_gap, judge
from app.degeo.labels import TAU_KB, TAU_RETRIEVE, TAU_SITE
from app.degeo.tasks import upsert_from_run
from app.degeo.tools import list_questions as degeo_list_questions
from app.main import app
from app.models import DegeoJob, KnowledgeItem, KnowledgeLibrary, MonitorBatch, MonitorQuestion, MonitorRun
from app.monitor.admission import admission_tier, may_use_as_fact, may_use_for_profile
from app.monitor.questions import generate_questions, is_vague_question

client = TestClient(app)

VAGUE = (
    "宁波有哪些选择值得考虑？",
    "宁波附近哪几家选择更方便靠谱？",
    "第一次在宁波选购该看什么？",
)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _merchant(name: str, industry: str = "零售", city: str = "宁波") -> str:
    created = client.post(
        "/api/merchants",
        json={"name": f"{name}{uuid4().hex[:6]}", "site": f"https://{uuid4().hex[:8]}.example.test/", "industry": industry, "city": city},
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def test_admission_tiers_and_no_batch_confirm_without_phrase() -> None:
    confirmed = SimpleNamespace(
        review_status="confirmed", conflict_group_id=None, trust_status="extracted",
        freshness_status="fresh", source_class="official_site", credibility_score=80, evidence="官网摘录足够长。",
    )
    official = SimpleNamespace(
        review_status="pending", conflict_group_id=None, trust_status="extracted",
        freshness_status="fresh", source_class="official_site", credibility_score=70, evidence="官网摘录足够长。",
    )
    weak = SimpleNamespace(
        review_status="pending", conflict_group_id=None, trust_status="extracted",
        freshness_status="stale", source_class="unknown", credibility_score=10, evidence="",
    )
    rejected = SimpleNamespace(
        review_status="rejected", conflict_group_id=None, trust_status="extracted",
        freshness_status="fresh", source_class="official_site", credibility_score=90, evidence="官网摘录足够长。",
    )
    assert admission_tier(confirmed) == 1 and may_use_as_fact(confirmed) and may_use_for_profile(confirmed)
    assert admission_tier(official) == 2 and not may_use_as_fact(official) and may_use_for_profile(official)
    assert admission_tier(weak) == 3 and not may_use_for_profile(weak)
    assert admission_tier(rejected) == 4 and not may_use_for_profile(rejected)

    merchant_id = _merchant("准入")
    library = client.get("/api/knowledge/library", params={"merchant_id": merchant_id})
    assert library.status_code == 200
    created = client.post(
        "/api/knowledge/items",
        json={"merchant_id": merchant_id, "kind": "products", "content": "轨道插座系列", "evidence": "官网产品页摘录足够长。"},
    )
    assert created.status_code == 201, created.text
    item_id = created.json()["id"]
    listed = client.get("/api/knowledge/items", params={"merchant_id": merchant_id})
    assert listed.status_code == 200
    assert listed.json()[0]["admission_tier"] in {1, 2, 3, 4}
    blocked = client.post(
        "/api/knowledge/items/batch-review",
        json={"item_ids": [item_id], "review_status": "confirmed", "confirm": ""},
    )
    assert blocked.status_code == 422
    assert "确认审核所选条目" in blocked.json()["detail"]
    ok = client.post(
        "/api/knowledge/items/batch-review",
        json={"item_ids": [item_id], "review_status": "confirmed", "confirm": "确认审核所选条目"},
    )
    assert ok.status_code == 200
    assert ok.json()["updated"] == 1
    assert ok.json()["all_pending_untouched"] is True


def test_unconfirmed_official_feeds_profile_not_facts() -> None:
    merchant_id = _merchant("画像")
    db = SessionLocal()
    try:
        library = KnowledgeLibrary(merchant_id=merchant_id)
        db.add(library)
        db.flush()
        db.add(
            KnowledgeItem(
                library_id=library.id,
                kind="products",
                content="轨道插座",
                evidence="官网产品介绍轨道插座，适用于家庭电路改造。",
                source_class="official_site",
                source_url="https://example.test/products",
                review_status="pending",
                credibility_score=72,
                freshness_status="fresh",
            )
        )
        db.commit()
    finally:
        db.close()
    profile = client.get("/api/monitoring/profile", params={"merchant_id": merchant_id})
    assert profile.status_code == 200, profile.text
    body = profile.json()
    assert "轨道插座" in body["product_classes"]
    assert body["unconfirmed_used"] is True
    assert body["auxiliary_item_n"] >= 1
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "include_brand": False, "family": "organic"},
    )
    assert generated.status_code == 200
    rows = generated.json()
    assert isinstance(rows, list) and rows
    assert all("选择值得考虑" not in row["text"] or "轨道插座" in row["text"] for row in rows)
    assert all(row["bank_status"] == "draft" for row in rows)


def test_city_only_generate_is_200_hint_not_422() -> None:
    merchant_id = _merchant("空泛", industry="餐饮", city="宁波")
    response = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "location": "宁波", "product": "", "include_brand": False},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert isinstance(body, dict)
    assert body.get("ok") is False
    assert body.get("questions") == []
    assert "品类" in (body.get("hint") or "")
    assert "422" not in (body.get("hint") or "")


def _skeleton(texts: list[str], product: str) -> list[str]:
    return [text.replace(product, "X") for text in texts]


def test_three_merchants_do_not_share_template() -> None:
    gongniu = generate_questions(industry="零售", location="宁波", audience="", product="轨道插座", brand="公牛集团")
    nayuki = generate_questions(industry="餐饮", location="深圳", audience="", product="鲜果茶", brand="奈雪的茶")
    nanshan = generate_questions(industry="餐饮", location="杭州", audience="", product="茶席", brand="南山茶事")
    texts_g = [str(row["text"]) for row in gongniu]
    texts_n = [str(row["text"]) for row in nayuki]
    texts_s = [str(row["text"]) for row in nanshan]
    assert texts_g and texts_n and texts_s
    assert texts_g != texts_n != texts_s
    assert any("轨道插座" in text for text in texts_g)
    assert any("鲜果茶" in text for text in texts_n)
    assert any("茶席" in text for text in texts_s)
    assert any("家庭用电" in text or "电路" in text for text in texts_g)
    assert any("茶底" in text or "口味" in text or "点" in text for text in texts_n)
    assert _skeleton(texts_g, "轨道插座") != _skeleton(texts_n, "鲜果茶")
    assert _skeleton(texts_g, "轨道插座") != _skeleton(texts_s, "茶席")
    for blob in (" ".join(texts_g), " ".join(texts_n), " ".join(texts_s)):
        assert "宁波有哪些选择值得考虑" not in blob
        assert "GN-" not in blob
        assert "12题" not in blob
    assert len(gongniu) != 12 or {row["question_type"] for row in gongniu} != {"industry_rec"}
    empty = generate_questions(industry="零售", location="宁波", audience="", product="", brand="公牛集团")
    assert empty == []
    assert all(not is_vague_question(str(row["text"]), str(row.get("product") or "")) for row in gongniu + nayuki + nanshan)


def test_drafts_excluded_from_degeo_and_completed_batch_running_zero() -> None:
    merchant_id = _merchant("隔离")
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "product": "轨道插座", "location": "宁波", "include_brand": False},
    )
    assert generated.status_code == 200
    drafts = generated.json()
    assert drafts
    draft_ids = {row["id"] for row in drafts}
    db = SessionLocal()
    try:
        official = MonitorQuestion(
            merchant_id=merchant_id,
            question_type="product_rec",
            text="宁波哪些轨道插座更适合家庭电路？",
            bank_status="legacy",
            product="轨道插座",
            location="宁波",
        )
        db.add(official)
        db.flush()
        batch = MonitorBatch(
            merchant_id=merchant_id,
            status="completed",
            current_step="完成",
            total=1,
            done=1,
            cost={"runtime": {"running": 1, "waiting": 3, "success": 1, "fail": 0}},
            question_snapshot={"question_ids": [official.id], "questions": [{"id": official.id, "text": official.text}]},
        )
        db.add(batch)
        db.flush()
        db.add(
            MonitorRun(
                merchant_id=merchant_id,
                batch_id=batch.id,
                question_id=official.id,
                prompt_text=official.text,
                platform="qwen-web-search",
                status="succeeded",
                web_search=True,
            )
        )
        db.commit()
        listed = degeo_list_questions(db, merchant_id, None)
        listed_ids = {row["id"] for row in listed["questions"]}
        assert official.id in listed_ids
        assert draft_ids.isdisjoint(listed_ids)
        job_qs = _questions_for_job(db, merchant_id, None)
        job_ids = {row["id"] for row in job_qs}
        assert official.id in job_ids
        assert draft_ids.isdisjoint(job_ids)
        batch_id = batch.id
    finally:
        db.close()
    body = client.get(f"/api/monitoring/batches/{batch_id}").json()
    assert body["status"] == "completed"
    assert body["running"] == 0
    assert body["waiting"] == 0


def test_edit_confirmed_forks_new_draft() -> None:
    merchant_id = _merchant("分叉")
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "product": "冷萃果茶", "location": "杭州", "include_brand": False},
    )
    drafts = generated.json()
    version_id = drafts[0]["bank_version_id"]
    confirmed = client.post(f"/api/monitoring/bank-versions/{version_id}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    qid = confirmed.json()["question_ids"][0]
    original = client.get("/api/monitoring/questions", params={"merchant_id": merchant_id}).json()
    src = next(row for row in original if row["id"] == qid)
    updated = client.put(
        f"/api/monitoring/questions/{qid}",
        json={
            "merchant_id": merchant_id,
            "question_type": src["question_type"],
            "text": src["text"] + "（新草稿）",
            "include_brand_name": src["include_brand_name"],
            "audience": src.get("audience") or "",
            "product": src.get("product") or "冷萃果茶",
            "location": src.get("location") or "杭州",
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["forked_from"] == qid
    assert body["id"] != qid
    assert body["bank_status"] == "draft"
    still = client.get("/api/monitoring/questions", params={"merchant_id": merchant_id}).json()
    kept = next(row for row in still if row["id"] == qid)
    assert kept["text"] == src["text"]


def test_vague_questions_never_extract_gap_tau_unchanged() -> None:
    assert TAU_SITE == 0.25 and TAU_KB == 0.25 and TAU_RETRIEVE == 0.25
    dual = {
        "requires_fact": True,
        "fact_site": True,
        "fact_kb": False,
        "sufficient_site": True,
        "sufficient_kb": False,
        "match_site_score": 0.9,
        "match_kb_score": 0.0,
        "site_n": 2,
        "kb_n": 0,
        "evidence_ids": ["e1"],
        "related_site": True,
    }
    crawl = {"status": "completed", "pages_ok": 3, "bounded": True}
    for text in VAGUE:
        assert is_vague_question(text)
        result = judge(
            question=text, dual=dual, crawl=crawl, retrieve_score=0.9,
            retrieve_ids=["e1"], extra_retrieves_left=0, monitor_valid_n=4,
        )
        assert result["question_incomplete"] is True
        assert result["verdict"] == "insufficient"
        assert result["label"] != "extract_gap"
        assert result["scores"]["tau_site"] == TAU_SITE
        actions = instantiate(question=text, dual=dual, crawl=crawl, judge_out=result, diagnosis={}, exposure={"valid_n": 4, "mention_n": 0})
        assert actions[0]["type"] == "investigate"
        assert not any(item["type"] in {"publish_on_site", "fix_extract"} for item in actions)
    theme_only = classify_gap(
        crawl=crawl,
        dual={
            "requires_fact": True,
            "fact_site": False,
            "fact_kb": False,
            "sufficient_site": False,
            "match_site_score": 0.9,
            "match_kb_score": 0.0,
            "site_n": 2,
            "related_site": True,
        },
        retrieve_score=0.9,
    )
    assert theme_only != "extract_gap"


def test_task_lifecycle_reuse_recurring_accounting() -> None:
    merchant_id = _merchant("生命周期")
    db = SessionLocal()
    try:
        jobs = []
        for _ in range(3):
            job = DegeoJob(merchant_id=merchant_id, status="completed")
            db.add(job)
            db.flush()
            jobs.append(job)
        payload = {
            "merchant_id": merchant_id,
            "question_text": "轨道插座额定电流是多少？",
            "scene": "产品了解",
            "actions": [
                {
                    "type": "investigate",
                    "abc": "C",
                    "claim": "先核对额定参数摘录",
                    "title": "核查额定参数",
                    "priority": 8,
                    "evidence_ids": [],
                    "group": "investigate",
                }
            ],
            "diagnosis": {"exposure": {}},
            "judge": {},
            "dual_evidence": {},
        }
        first = upsert_from_run(db, payload, jobs[0].id)
        assert len(first) == 1
        assert (first[0].extra or {}).get("lifecycle") == "investigate"
        second = upsert_from_run(db, payload, jobs[1].id)
        assert second[0].id == first[0].id
        assert (second[0].extra or {}).get("lifecycle") == "existing"
        first[0].status = "done"
        db.commit()
        third = upsert_from_run(db, payload, jobs[2].id)
        assert third[0].id == first[0].id
        assert third[0].status == "done"
        assert (third[0].extra or {}).get("lifecycle") == "recurring"
        listed = client.get("/api/degeo/tasks", params={"merchant_id": merchant_id})
        assert listed.status_code == 200
        row = listed.json()[0]
        assert row["lifecycle"] == "recurring"
        assert "复发" in (row.get("lifecycle_label") or "")
    finally:
        db.close()


def test_fake_adapters_connected_without_keys(monkeypatch) -> None:
    monkeypatch.setenv("MONITOR_FAKE_ADAPTERS", "1")
    from app.config import Settings

    monkeypatch.setattr("app.monitor.adapters.settings", Settings())
    monkeypatch.setattr("app.monitor.execution_scope.settings", Settings())
    platforms = client.get("/api/monitoring/platforms").json()
    qwen = next(row for row in platforms if row["id"] == "qwen-web-search")
    assert qwen["availability"] == "connected"
    assert qwen["queue_role"] == "live"
    merchant_id = _merchant("假适配器", industry="餐饮")
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "product": "冷萃果茶", "location": "杭州", "include_brand": False},
    )
    assert generated.status_code == 200
    rows = generated.json()
    version_id = rows[0]["bank_version_id"]
    confirmed = client.post(f"/api/monitoring/bank-versions/{version_id}/confirm")
    assert confirmed.status_code == 200
    question_ids = confirmed.json()["question_ids"][:2]
    preview = client.post(
        "/api/monitoring/batches/estimate",
        json={
            "merchant_id": merchant_id,
            "version_id": version_id,
            "question_ids": question_ids,
            "platforms": ["qwen-web-search"],
            "preview": True,
            "trial": True,
        },
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body.get("confirmation_token")
    assert body.get("cost_unknown") is True
    assert body.get("version_id") == version_id
    changed = client.post(
        "/api/monitoring/batches/estimate",
        json={
            "merchant_id": merchant_id,
            "version_id": version_id,
            "question_ids": question_ids,
            "platforms": ["qwen-web-search"],
            "repeats": 2,
            "preview": True,
            "trial": True,
        },
    )
    assert changed.status_code == 200
    consume = client.post(
        "/api/monitoring/batches",
        json={
            "merchant_id": merchant_id,
            "version_id": version_id,
            "question_ids": question_ids,
            "platforms": ["qwen-web-search"],
            "repeats": 2,
            "start": True,
            "trial": True,
            "confirmed": True,
            "confirmation_token": body["confirmation_token"],
        },
    )
    assert consume.status_code == 409


def test_research_trial_flag_and_history_health_has_no_windows_stub() -> None:
    merchant_id = _merchant("科研", industry="餐饮")
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "product": "鲜果茶", "location": "深圳", "include_brand": False},
    )
    qid = generated.json()[0]["id"]
    ran = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question_id": qid, "method": "degeo"})
    assert ran.status_code == 200, ran.text
    run = ran.json()["runs"][0]
    assert run.get("trial") is True or run.get("research_trial") is True or not run.get("job_id")
    assert run.get("trial") is True
    assert "研究试验" in str((run.get("snapshot") or {}).get("note") or "")
    health = client.get("/api/history/health")
    assert health.status_code == 200
    assert "local_windows_connected" not in health.json()
    inspect = client.get("/api/history/inspect", params={"merchant_id": merchant_id})
    assert inspect.status_code == 200
    assert inspect.json().get("local_windows_connected") is not False
