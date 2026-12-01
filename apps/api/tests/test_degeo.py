from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import settings
from app.degeo.intent import label_intent
from app.degeo.judge import classify_gap, judge
from app.degeo.labels import GAP_LABELS, TAU_SITE
from app.degeo.similarity import skip_embed
from app.diagnosis.rules import POINTS, RULE_VERSION
from app.main import app

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def test_diagnosis_weights_unchanged() -> None:
    assert RULE_VERSION == "jianyin-geo-tech-v1"
    assert sum(POINTS.values()) == 100
    assert POINTS["reachability"] == 14
    assert POINTS["schema"] == 14
    assert POINTS["citability"] == 10


def test_skip_embed_still_on() -> None:
    assert skip_embed() is True


def test_intent_pq_dimensions() -> None:
    broad = label_intent("industry_rec", "有哪些齿科值得考虑？")
    assert broad["intent_p"] == "P1"
    assert broad["intent_q"] == "Q1"
    geo = label_intent("geo_rec", "杭州附近哪几家齿科更方便？", location="杭州")
    assert geo["intent_p"] == "P2"
    assert geo["intent_q"] == "Q3"
    decision = label_intent("decision", "第一次选齿科该看什么？")
    assert decision["intent_p"] == "P4"
    assert decision["intent_q"] == "Q4"
    unique = label_intent("decision", "杭州儿童齿科哪家最好？", location="杭州", product="涂氟")
    assert unique["intent_p"] == "P5"
    assert unique["intent_q"] == "Q5"


def test_strict_labels_and_limited_crawl_is_not_whole_site() -> None:
    assert "missing_site" in GAP_LABELS
    crawl = classify_gap(
        crawl={"status": "never", "pages_ok": 0},
        dual={"match_site_score": 0, "match_kb_score": 0, "site_n": 0, "kb_n": 0},
        retrieve_score=0,
    )
    assert crawl == "crawl_gap"
    bounded = classify_gap(
        crawl={"status": "completed", "pages_ok": 3, "hit_page_cap": True, "max_pages": 10},
        dual={"match_site_score": 0.05, "match_kb_score": 0.8, "site_n": 3, "kb_n": 2},
        retrieve_score=0.05,
    )
    assert bounded == "missing_site"
    extract = classify_gap(
        crawl={"status": "completed", "pages_ok": 2},
        dual={"match_site_score": 0.7, "match_kb_score": 0.05, "site_n": 2, "kb_n": 0},
        retrieve_score=0.7,
    )
    assert extract == "extract_gap"
    retrieve = classify_gap(
        crawl={"status": "completed", "pages_ok": 2},
        dual={"match_site_score": 0.8, "match_kb_score": 0.8, "site_n": 2, "kb_n": 2},
        retrieve_score=0.05,
    )
    assert retrieve == "retrieve_gap"
    kb_only = classify_gap(
        crawl={"status": "completed", "pages_ok": 3, "hit_page_cap": True},
        dual={"match_site_score": 0.05, "match_kb_score": 0.8, "site_n": 3, "kb_n": 2},
        retrieve_score=0.05,
    )
    assert kb_only == "missing_site"


def test_judge_schema_and_no_ge_internal_cause() -> None:
    result = judge(
        question="儿童涂氟多少钱？",
        crawl={"status": "completed", "pages_ok": 1, "bounded": True, "max_pages": 10},
        dual={"match_site_score": 0.05, "match_kb_score": 0.9, "site_n": 1, "kb_n": 1, "evidence_ids": ["E1"], "embed_skipped": True},
        retrieve_score=0.05,
        retrieve_ids=["E1"],
        extra_retrieves_left=2,
        monitor_valid_n=0,
    )
    assert set(result) >= {"sufficient", "gaps", "evidence_ids", "uncertainty", "next_action"}
    assert result["gaps"][0]["label"] in GAP_LABELS
    assert "truncation" not in str(result).lower()
    assert result["uncertainty"]["crawl_bounded"] is True
    assert "整站" in result["uncertainty"]["reason"] or "子集" in result["uncertainty"]["reason"]


def test_meta_and_intent_endpoint() -> None:
    meta = client.get("/api/degeo/meta").json()
    assert meta["engine_version"] == "jianyin-degeo-v8.0"
    assert meta["auto_publish"] is False
    assert meta["live_api"] is False
    assert meta["training"] is False
    assert meta["reproduction"] is False
    assert meta["semantic_edges"] == 0
    assert meta["weights_frozen"] == "jianyin-geo-tech-v1"
    preview = client.get("/api/degeo/intent", params={"question_type": "industry_rec", "text": "附近有哪些茶饮？"})
    assert preview.status_code == 200
    assert preview.json()["intent_p"] == "P1"


def test_workbench_run_never_publishes_and_skips_embed() -> None:
    created = client.post(
        "/api/merchants",
        json={"name": "DEGEO接口口腔", "site": "https://degeo-api.example.test/", "industry": "医疗", "city": "杭州", "competitors": []},
    )
    assert created.status_code == 201
    merchant_id = created.json()["id"]
    try:
        listed = client.post("/api/degeo/tools/get_merchant", json={"merchant_id": merchant_id})
        assert listed.status_code == 200
        assert listed.json()["ok"] is True
        ran = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question": "附近有哪些齿科值得考虑？", "persist": True})
        assert ran.status_code == 200
        body = ran.json()
        assert body["auto_publish"] is False
        assert body["live_api"] is False
        assert body["semantic_edges"] == 0
        assert body["runs"]
        run = body["runs"][0]
        assert run["judge"]["label"] == "crawl_gap"
        assert "暂无可用证据" in (run.get("merchant_headline") or "")
        assert run["snapshot"]["geo_uplift"] is None
        assert run["snapshot"]["visibility_after"] is None
        assert run["features"]["embed_skipped"] is True
        assert run["auto_publish"] is False
        assert all(item.get("auto_publish") is False for item in run["actions"])
        stored = client.get("/api/degeo/runs", params={"merchant_id": merchant_id})
        assert stored.status_code == 200
        assert stored.json()
        features = client.get("/api/degeo/features", params={"merchant_id": merchant_id}).json()
        assert features["trained"] is False
        assert features["rows"]
        assert features["rows"][0]["geo_uplift"] is None
    finally:
        engine = create_engine(settings.database_url)
        with engine.begin() as connection:
            connection.execute(text("delete from degeo_tasks where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from degeo_runs where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from degeo_jobs where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from retrieval_queries where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})


def test_extract_gap_on_seeded_site_passage() -> None:
    created = client.post(
        "/api/merchants",
        json={"name": "DEGEO抽口腔", "site": "https://degeo-extract.example.test/", "industry": "医疗", "city": "杭州", "competitors": []},
    )
    merchant_id = created.json()["id"]
    from app.db import SessionLocal
    from app.models import CrawlJob, KnowledgeLibrary, MonitorQuestion, PagePassage

    db = SessionLocal()
    try:
        library = KnowledgeLibrary(merchant_id=merchant_id)
        db.add(library)
        db.flush()
        job = CrawlJob(library_id=library.id, merchant_id=merchant_id, requested_url="https://degeo-extract.example.test/", status="completed", pages_ok=1, pages_found=1, pages_done=1)
        db.add(job)
        db.flush()
        db.add(
            PagePassage(
                library_id=library.id,
                merchant_id=merchant_id,
                source_url="https://degeo-extract.example.test/price",
                content="儿童涂氟参考价 180 元/次，含检查。",
                evidence="儿童涂氟参考价 180 元/次，含检查。",
                content_hash="degeo-extract-price",
                source_class="official_site",
            )
        )
        question = MonitorQuestion(merchant_id=merchant_id, question_type="product_rec", text="涂氟参考价", product="涂氟")
        db.add(question)
        db.commit()
        qid = question.id
    finally:
        db.close()
    try:
        ran = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question_id": qid, "persist": True})
        assert ran.status_code == 200
        run = ran.json()["runs"][0]
        assert run["judge"]["label"] == "extract_gap"
        assert run["dual_evidence"]["match_site_score"] >= TAU_SITE
        assert run["dual_evidence"]["match_kb_score"] < TAU_SITE
        assert run["judge"]["gaps"][0]["label"] == "extract_gap"
        assert any(item["type"] == "fix_extract" for item in run["actions"])
        assert all(item.get("evidence_ids") for item in run["actions"] if item["type"] != "do_not_act")
        graph = client.get("/api/knowledge/graph", params={"merchant_id": merchant_id})
        assert graph.status_code == 200
        assert graph.json()["semantic_edges"] == 0
    finally:
        engine = create_engine(settings.database_url)
        with engine.begin() as connection:
            connection.execute(text("delete from degeo_tasks where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from degeo_runs where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from degeo_jobs where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from retrieval_queries where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from monitor_questions where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from page_passages where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from crawl_jobs where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from knowledge_libraries where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})


def test_unconfigured_monitor_is_not_negative_recommend() -> None:
    created = client.post(
        "/api/merchants",
        json={"name": "DEGEO监测口腔", "site": "https://degeo-mon.example.test/", "industry": "医疗", "city": "杭州", "competitors": []},
    )
    merchant_id = created.json()["id"]
    from app.db import SessionLocal
    from app.models import MonitorBatch, MonitorRun

    db = SessionLocal()
    try:
        batch = MonitorBatch(merchant_id=merchant_id, status="completed", total=1, done=1)
        db.add(batch)
        db.flush()
        db.add(
            MonitorRun(
                batch_id=batch.id,
                merchant_id=merchant_id,
                prompt_text="杭州儿童齿科哪家值得考虑？",
                platform="deepseek-chat",
                kind="plain_llm",
                web_search=False,
                status="unconfigured",
                evidence={"stub": True},
                error_message="未配置密钥，没有编造结果。",
            )
        )
        db.commit()
    finally:
        db.close()
    try:
        vis = client.post("/api/degeo/tools/summarize_visibility", json={"merchant_id": merchant_id}).json()
        assert vis["data_quality"]["unconfigured_n"] == 1
        assert vis["valid_n"] == 0
        ran = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question": "杭州儿童齿科哪家值得考虑？"})
        exposure = ran.json()["runs"][0]["diagnosis"]["exposure"]
        assert exposure["unconfigured_n"] >= 1
        assert exposure["invented_ge_cause"] is False
        assert "unconfigured_not_a_negative_recommend" in exposure["data_quality"]
        baseline = ran.json()["runs"][0]["diagnosis"]["agentgeo_baseline"]
        assert baseline["not_a_reproduction"] is True
        if baseline["stage"] == "S4_observed":
            assert baseline["cause"] == "unknown"
    finally:
        engine = create_engine(settings.database_url)
        with engine.begin() as connection:
            connection.execute(text("delete from degeo_tasks where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from degeo_runs where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from degeo_jobs where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from monitor_runs where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from monitor_batches where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from retrieval_queries where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})


def test_unknown_tool_rejected() -> None:
    response = client.post("/api/degeo/tools/rewrite_live_site", json={})
    assert response.status_code == 404
