from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import settings
from app.db import SessionLocal
from app.degeo.actions import score_action
from app.degeo.facts import fact_supported
from app.degeo.intent import label_intent
from app.degeo.judge import classify_gap
from app.degeo.labels import TAU_SITE
from app.degeo.scenes import detect_scene
from app.main import app
from app.models import CrawlJob, KnowledgeItem, KnowledgeLibrary, MonitorBatch, MonitorQuestion, MonitorRun, PagePassage

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _purge(merchant_id: str) -> None:
    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        connection.execute(text("delete from degeo_tasks where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from degeo_runs where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from degeo_jobs where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from monitor_runs where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from monitor_batches where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from monitor_questions where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from knowledge_items where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
        connection.execute(text("delete from page_passages where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from crawl_jobs where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from knowledge_libraries where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from retrieval_queries where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})


def _merchant(name: str, site: str, industry: str = "零售") -> str:
    created = client.post("/api/merchants", json={"name": name, "site": site, "industry": industry, "city": "杭州", "competitors": []})
    assert created.status_code == 201
    return created.json()["id"]


def _library(merchant_id: str, status: str = "completed", pages_ok: int = 2) -> tuple[str, str]:
    db = SessionLocal()
    try:
        library = KnowledgeLibrary(merchant_id=merchant_id)
        db.add(library)
        db.flush()
        job = CrawlJob(
            library_id=library.id,
            merchant_id=merchant_id,
            requested_url="https://example.test/",
            status=status,
            pages_ok=pages_ok,
            pages_found=pages_ok,
            pages_done=pages_ok,
        )
        db.add(job)
        db.commit()
        return library.id, job.id
    finally:
        db.close()


def _passage(library_id: str, merchant_id: str, content: str, suffix: str) -> None:
    db = SessionLocal()
    try:
        db.add(
            PagePassage(
                library_id=library_id,
                merchant_id=merchant_id,
                source_url=f"https://example.test/{suffix}",
                content=content,
                evidence=content,
                content_hash=f"hash-{suffix}-{merchant_id[:8]}",
                source_class="official_site",
            )
        )
        db.commit()
    finally:
        db.close()


def _item(library_id: str, kind: str, content: str, source_class: str = "official_site") -> None:
    db = SessionLocal()
    try:
        db.add(
            KnowledgeItem(
                library_id=library_id,
                kind=kind,
                content=content,
                evidence=content,
                source_class=source_class,
                source_url="https://example.test/item",
                review_status="pending",
            )
        )
        db.commit()
    finally:
        db.close()


def _question(merchant_id: str, text: str, question_type: str = "decision") -> str:
    db = SessionLocal()
    try:
        row = MonitorQuestion(merchant_id=merchant_id, question_type=question_type, text=text)
        db.add(row)
        db.commit()
        return row.id
    finally:
        db.close()


def test_fact_questions_are_not_p4q4() -> None:
    products = label_intent("decision", "公牛集团有哪些主要产品？")
    assert products["scene"] == "产品了解"
    assert products["intent_p"] != "P4"
    assert products["intent_q"] != "Q4"
    hotline = label_intent("decision", "全国统一服务热线是多少？")
    assert hotline["scene"] == "售后与联系方式"
    assert hotline["scene_kind"] == "contact"
    assert hotline["intent_p"] != "P4"
    hours = label_intent("decision", "诊所营业时间是什么时候？")
    assert hours["intent_p"] != "P4"
    decision = label_intent("decision", "第一次选齿科该看什么？")
    assert decision["intent_p"] == "P4"
    assert decision["intent_q"] == "Q4"


def test_contact_scene_beats_products_kind() -> None:
    scene = detect_scene("全国统一服务热线")
    assert scene.kind == "contact"
    assert fact_supported("contact", "全国统一服务热线 400-810-9818")
    assert not fact_supported("contact", "装饰开关、转换器、轨道插座是主要产品")


def test_negative_priority_is_clamped() -> None:
    item = {"scores": {"s": 0.1, "c": 0.0, "e": 0.0, "g": 0.0, "r": 0.0, "k": 4.0, "u": 0.0}}
    value = score_action(item)
    assert value >= 0
    assert item["priority"] >= 0
    assert item["score_breakdown"]["clamped"] is True


def test_gongniu_products_covered_not_unknown_headline() -> None:
    merchant_id = _merchant("测试公牛集团", "https://gongniu-fixture.example.test/", "零售")
    try:
        library_id, _ = _library(merchant_id)
        _passage(library_id, merchant_id, "公牛集团主要产品包括装饰开关、转换器、轨道插座与数码配件。", "products")
        _item(library_id, "products", "产品线覆盖开关插座、转换器与轨道插座。")
        qid = _question(merchant_id, "公牛集团有哪些主要产品？", "product_rec")
        ran = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question_id": qid, "persist": True})
        assert ran.status_code == 200
        run = ran.json()["runs"][0]
        assert run["dual_evidence"]["match_site_score"] >= TAU_SITE
        assert run["dual_evidence"]["match_kb_score"] >= TAU_SITE
        assert run["dual_evidence"]["fact_site"] is True
        assert run["dual_evidence"]["fact_kb"] is True
        assert run["judge"]["verdict"] == "covered"
        assert run["merchant_headline"] == "该场景已有官网与知识库证据"
        assert "无法判定" not in (run["merchant_headline"] or "")
        assert run["dual_evidence"]["site_doc"]["excerpt"]
        assert run["scene"] == "产品了解"
    finally:
        _purge(merchant_id)


def test_gongniu_hotline_extract_gap_is_contact_not_products() -> None:
    merchant_id = _merchant("测试公牛热线", "https://gongniu-hotline.example.test/", "零售")
    try:
        library_id, _ = _library(merchant_id)
        _passage(library_id, merchant_id, "全国统一服务热线 400-810-9818，工作日受理投诉与咨询。", "contact")
        _item(library_id, "products", "装饰开关、转换器、轨道插座是主要产品。", "manual")
        qid = _question(merchant_id, "全国统一服务热线是多少？", "decision")
        ran = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question_id": qid, "persist": True})
        assert ran.status_code == 200
        run = ran.json()["runs"][0]
        assert run["judge"]["scene_kind"] == "contact"
        assert run["judge"]["label"] == "extract_gap"
        assert run["dual_evidence"]["site_kind"] != "products"
        assert run["dual_evidence"]["fact_site"] is True
        assert run["dual_evidence"]["fact_kb"] is False
        assert (run["gaps"] or [{}])[0].get("slot") == "contact"
        assert "products" not in ((run["gaps"] or [{}])[0].get("kind") or "")
    finally:
        _purge(merchant_id)


def test_nayuki_products_both_layers() -> None:
    merchant_id = _merchant("测试奈雪的茶", "https://nayuki-fixture.example.test/", "餐饮")
    try:
        library_id, _ = _library(merchant_id)
        _passage(library_id, merchant_id, "奈雪的茶畅销茶饮包括霸气橙子与瘦瘦小绿瓶。", "menu")
        _item(library_id, "products", "畅销商品：霸气橙子、畅畅小绿瓶。")
        qid = _question(merchant_id, "奈雪的茶有哪些畅销产品？", "product_rec")
        ran = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question_id": qid})
        run = ran.json()["runs"][0]
        assert run["judge"]["verdict"] == "covered"
        assert run["dual_evidence"]["site_doc"]["excerpt"]
        assert "霸气橙子" in run["dual_evidence"]["site_doc"]["excerpt"] or "橙子" in run["dual_evidence"]["kb_doc"]["excerpt"]
    finally:
        _purge(merchant_id)


def test_nanshan_no_crawl_is_not_zero_quality() -> None:
    merchant_id = _merchant("测试南山茶事", "https://nanshan-fixture.example.test/", "餐饮")
    try:
        ran = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question": "南山茶事附近哪家方便？"})
        run = ran.json()["runs"][0]
        assert run["judge"]["label"] == "crawl_gap"
        assert run["judge"]["verdict"] == "crawl_gap"
        assert "暂无可用证据" in run["merchant_headline"]
        assert run["diagnosis"]["quality_available"] is False
        assert run["diagnosis"]["score"] is None
        assert run["dual_evidence"]["no_supply"] is True
    finally:
        _purge(merchant_id)


def test_unconfigured_monitor_not_recommended_and_visibility_null() -> None:
    merchant_id = _merchant("测试奈雪监测", "https://nayuki-mon.example.test/", "餐饮")
    try:
        db = SessionLocal()
        try:
            batch = MonitorBatch(merchant_id=merchant_id, status="completed", total=1, done=1)
            db.add(batch)
            db.flush()
            db.add(
                MonitorRun(
                    batch_id=batch.id,
                    merchant_id=merchant_id,
                    prompt_text="附近有哪些茶饮值得考虑？",
                    platform="qwen-web-search",
                    kind="web_enabled_api",
                    web_search=True,
                    status="unconfigured",
                    evidence={"stub": True},
                    error_message="未配置密钥。",
                )
            )
            db.commit()
        finally:
            db.close()
        vis = client.post("/api/degeo/tools/summarize_visibility", json={"merchant_id": merchant_id}).json()
        assert vis["valid_n"] == 0
        assert vis["visibility_score"] is None
        assert vis["recommend_rate"] is None
        ran = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question": "附近有哪些茶饮值得考虑？"})
        exposure = ran.json()["runs"][0]["diagnosis"]["exposure"]
        assert "unconfigured_not_a_negative_recommend" in exposure["data_quality"]
        assert "未被推荐" not in (exposure.get("merchant_observation") or "")
        job = client.post("/api/degeo/jobs", json={"merchant_id": merchant_id, "wait": True})
        assert job.status_code == 200
        report = job.json()["report"]
        assert report["sections"]["geo_overview"]["visibility_score"] is None
        assert report["geo_uplift"] is None
    finally:
        _purge(merchant_id)


def test_merchant_job_tasks_merge_and_isolation() -> None:
    gongniu = _merchant("测试公牛隔离", "https://gongniu-iso.example.test/", "零售")
    nanshan = _merchant("测试南山隔离", "https://nanshan-iso.example.test/", "餐饮")
    try:
        library_id, _ = _library(gongniu)
        _passage(library_id, gongniu, "公牛集团主要产品包括装饰开关、转换器、轨道插座。", "p")
        _item(library_id, "products", "开关插座与转换器。")
        _question(gongniu, "公牛集团有哪些主要产品？", "product_rec")
        _question(gongniu, "全国统一服务热线是多少？", "decision")
        n_lib, _ = _library(nanshan)
        _passage(n_lib, nanshan, "南山茶事私密菜单不得出现在公牛证据里。", "secret")
        first = client.post("/api/degeo/jobs", json={"merchant_id": gongniu, "wait": True})
        assert first.status_code == 200
        body = first.json()
        assert body["status"] == "completed"
        assert any(step.get("status") == "done" for step in body.get("pipeline") or [])
        assert not all(step.get("status") == "pending" for step in body.get("pipeline") or [])
        assert body["live_api"] is False
        assert body["geo_uplift"] is None
        assert body["total"] >= 2
        tools = body["report"]["tools_used"]
        assert "get_merchant" in tools
        assert body["report"]["tools_conditional"] is True
        blob = str(body["report"])
        assert "南山茶事私密菜单" not in blob
        tasks = client.get("/api/degeo/tasks", params={"merchant_id": gongniu}).json()
        n_first = len(tasks)
        second = client.post("/api/degeo/jobs", json={"merchant_id": gongniu, "wait": True})
        assert second.status_code == 200
        again = client.get("/api/degeo/tasks", params={"merchant_id": gongniu}).json()
        assert len(again) == n_first
        if again:
            patched = client.patch(f"/api/degeo/tasks/{again[0]['id']}", json={"status": "done"})
            assert patched.status_code == 200
            assert patched.json()["status"] == "done"
            assert patched.json()["effect_claimed"] is False
        nanshan_job = client.post("/api/degeo/jobs", json={"merchant_id": nanshan, "wait": True})
        assert nanshan_job.status_code == 200
        assert nanshan_job.json()["merchant_id"] == nanshan
        assert "测试公牛隔离" not in str(nanshan_job.json()["report"]["sections"]["geo_overview"])
    finally:
        _purge(gongniu)
        _purge(nanshan)


def test_job_cancel_endpoint() -> None:
    merchant_id = _merchant("测试取消优化", "https://cancel-degeo.example.test/")
    try:
        queued = client.post("/api/degeo/jobs", json={"merchant_id": merchant_id, "wait": False})
        assert queued.status_code == 200
        job_id = queued.json()["id"]
        cancelled = client.post(f"/api/degeo/jobs/{job_id}/cancel")
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] in {"cancelled", "cancelling", "completed"}
    finally:
        _purge(merchant_id)


def test_theme_only_not_extract_gap() -> None:
    dual = {
        "match_site_score": 0.69,
        "match_kb_score": 0.30,
        "site_n": 4,
        "kb_n": 4,
        "requires_fact": True,
        "fact_site": False,
        "fact_kb": False,
    }
    assert classify_gap(crawl={"status": "completed", "pages_ok": 4}, dual=dual, retrieve_score=0.4) == "insufficient"
