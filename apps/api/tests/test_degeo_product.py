from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import settings
from app.db import SessionLocal
from app.degeo.actions import monitor_sample_scopes, score_action
from app.degeo.diagnose import diagnose_exposure
from app.degeo.jobs import _questions_for_job
from app.degeo.tools import paired_compare_tool, summarize_visibility
from app.degeo.facts import fact_supported
from app.degeo.intent import label_intent
from app.degeo.judge import classify_gap
from app.degeo.labels import TAU_SITE
from app.main import app
from app.degeo.facts import evaluate_layers
from app.degeo.replay_export import replay_export
from app.degeo.report import _layer_evidence, build_report, site_coverage_state
from app.degeo.scenes import detect_scene
from app.degeo.tasks import fingerprint, upsert_from_run
from app.models import CrawlJob, DegeoJob, DegeoTask, KnowledgeItem, KnowledgeLibrary, MonitorBatch, MonitorQuestion, MonitorRun, PagePassage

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


def test_reputation_scene_before_brand_and_region() -> None:
    ningbo = detect_scene("测试品牌在宁波口碑怎么样？", "decision")
    assert ningbo.kind == "reputation"
    assert ningbo.label == "口碑与评价"
    assert ningbo.region == "宁波"
    assert ningbo.requires_fact is True
    general = detect_scene("测试品牌口碑怎么样？", "decision")
    assert general.kind == "reputation"
    assert general.region == ""
    products = detect_scene("测试品牌有哪些主要产品？", "product_rec")
    assert products.kind == "products"


def test_retail_prompt_does_not_entail_electrical_background() -> None:
    scene = detect_scene("宁波有哪些零售店值得考虑？", "decision")
    layers = evaluate_layers(scene, "杭州竞争力百强企业，荣获模范集体。员工总数超过一万人。", question="宁波有哪些零售店值得考虑？")
    assert layers.sufficient is False
    assert any("零售店" in reason for reason in layers.reject_reasons)


def test_honors_and_brand_name_are_not_reputation_facts() -> None:
    scene = detect_scene("测试品牌在杭州口碑怎么样？")
    honors = evaluate_layers(scene, "杭州竞争力百强企业，荣获模范集体与多项荣誉奖项。")
    assert honors.supports_fact is False
    assert honors.sufficient is False
    assert any("荣誉" in reason or "奖项" in reason for reason in honors.reject_reasons)
    culture = evaluate_layers(scene, "品牌文化手册标题", item_kind="brand_name")
    assert culture.sufficient is False
    people = evaluate_layers(scene, "员工总数超过一万人，并拓展到海外销售代理机构。")
    assert people.sufficient is False
    local = evaluate_layers(scene, "当地用户评价杭州门店口碑很好，消费者反馈服务稳定。")
    assert local.supports_fact is True
    assert local.sufficient is True
    wrong_city = evaluate_layers(scene, "当地用户评价上海门店口碑很好，消费者反馈服务稳定。")
    assert wrong_city.supports_fact is True
    assert wrong_city.sufficient is False


def test_synthetic_reputation_false_positives_and_true_positives() -> None:
    merchant_id = _merchant("测试口碑夹具", "https://reputation-fixture.example.test/", "零售")
    try:
        library_id, _ = _library(merchant_id)
        _passage(library_id, merchant_id, "公司创立于1995年。杭州竞争力百强企业，荣获模范集体。员工总数超过一万人，并拓展到海外销售代理。", "honors")
        _item(library_id, "brand_name", "品牌文化手册标题")
        _item(library_id, "products", "主要产品包括装饰开关、转换器与轨道插座。")
        _passage(library_id, merchant_id, "主要产品包括装饰开关、转换器与轨道插座。", "products")
        q_rep = _question(merchant_id, "测试口碑夹具口碑怎么样？", "decision")
        q_local = _question(merchant_id, "测试口碑夹具在杭州口碑怎么样？", "decision")
        q_prod = _question(merchant_id, "测试口碑夹具有哪些主要产品？", "product_rec")
        q_hot = _question(merchant_id, "全国统一服务热线是多少？", "decision")
        _passage(library_id, merchant_id, "全国统一服务热线 400-810-9818，工作日受理投诉。", "contact")
        rep = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question_id": q_rep, "persist": True}).json()["runs"][0]
        local = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question_id": q_local, "persist": True}).json()["runs"][0]
        prod = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question_id": q_prod, "persist": True}).json()["runs"][0]
        hot = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question_id": q_hot, "persist": True}).json()["runs"][0]
        assert rep["scene"] == "口碑与评价"
        assert rep["judge"]["verdict"] in {"theme_only", "insufficient"}
        assert rep["judge"]["verdict"] != "covered"
        assert any(item["type"] != "publish_on_site" for item in rep["actions"]) or not rep["actions"]
        assert not any(item.get("group") == "site_content" for item in rep["actions"])
        assert local["judge"]["verdict"] in {"theme_only", "insufficient"}
        assert local["dual_evidence"]["scene_region"] == "杭州"
        assert prod["judge"]["verdict"] == "covered"
        assert hot["judge"]["scene_kind"] == "contact"
        job = client.post("/api/degeo/jobs", json={"merchant_id": merchant_id, "wait": True})
        assert job.status_code == 200
        body = job.json()
        assert body["historic"] is True
        assert body["rerun"] is False
        assert body["presentation_note"]
        view = body["report"]["merchant_view"]
        assert view["schema"] == "jianyin-merchant-report-v2"
        assert "conclusions" in view
        blob = str(view)
        assert "不是曝光提升" in blob or "内部" in blob
        types = [item.get("type") for item in (body["report"]["merchant_view"]["recommended_fixes"].get("site_content") or [])]
        assert "publish_on_site" not in types
        investigate = view["recommended_fixes"]["investigate"]
        assert any("口碑" in (item.get("title") or "") or item.get("group") == "investigate" for item in investigate)
        tech = view["recommended_fixes"]["technology"]
        titles = [item.get("title") for item in tech]
        assert len(titles) == len(set(titles)) or len(tech) <= 3
        rep_issue = next(item for item in view["major_issues"] if "口碑怎么样" in (item.get("question") or "") and "杭州" not in (item.get("question") or ""))
        site = (rep_issue.get("evidence") or {}).get("site") or {}
        assert site.get("retrieved") is True
        assert site.get("role") == "rejected"
        assert site.get("supports_claim") is False
        assert "暂无可用证据" not in (site.get("excerpt") or "")
        assert "荣获" in (site.get("excerpt") or "") or "荣誉" in (site.get("excerpt") or "") or "员工" in (site.get("excerpt") or "")
        assert any("荣誉" in reason or "奖项" in reason or "自评" in reason or "口碑" in reason for reason in (site.get("reject") or []))
        kb = (rep_issue.get("evidence") or {}).get("kb") or {}
        if kb.get("retrieved"):
            assert kb.get("supports_claim") is False
            assert kb.get("role") == "rejected"
    finally:
        _purge(merchant_id)


def test_zero_score_match_still_attaches_retrieved_excerpt() -> None:
    from app.degeo.evidence import Doc, best_match

    docs = [
        Doc(
            row_id="honors-1",
            table="page_passages",
            kind="passage",
            layer="site",
            content="杭州竞争力百强企业，荣获模范集体。",
            source_class="official_site",
            source_url="https://example.test/honors",
        )
    ]
    match = best_match("完全无关的问句没有重叠词xyz", docs, None, 0.25, "reputation")
    assert match.size == 1
    assert match.doc is not None
    assert "荣获" in match.doc.content


def test_true_positive_local_reputation_is_sufficient() -> None:
    merchant_id = _merchant("测试口碑真阳", "https://rep-true.example.test/", "零售")
    try:
        library_id, _ = _library(merchant_id)
        _passage(library_id, merchant_id, "当地用户评价杭州门店口碑很好，消费者反馈服务稳定，回头客多。", "review")
        _item(library_id, "faq", "消费者评价杭州门店口碑很好，用户反馈服务稳定。")
        qid = _question(merchant_id, "测试口碑真阳在杭州口碑怎么样？")
        run = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question_id": qid}).json()["runs"][0]
        assert run["scene"] == "口碑与评价"
        assert run["dual_evidence"]["fact_site"] is True
        assert run["judge"]["verdict"] in {"covered", "extract_gap"}
        assert run["judge"]["evidence_layers"]["sufficient_to_answer"] is True
    finally:
        _purge(merchant_id)


def test_legacy_report_is_snapshot_and_done_tasks_stay() -> None:
    merchant_id = _merchant("测试历史快照", "https://legacy-report.example.test/")
    db = SessionLocal()
    try:
        old_report = {
            "engine_version": "jianyin-degeo-v8.0",
            "task_n": 1,
            "sections": {
                "geo_overview": {"headline": "旧结论不得改写成新跑", "valid_n": 3, "quality": {"available": True, "score": 70, "note": "旧"}},
                "executable_tasks": {
                    "A": [{"id": "legacy-a", "abc": "A", "title": "当时的官网任务", "status": "pending", "priority": 10, "description": "旧任务"}],
                    "B": [],
                    "C": [],
                },
                "knowledge_gaps": [{"question": "旧问句", "verdict": "covered", "headline": "该场景已有官网与知识库证据"}],
            },
        }
        job = DegeoJob(merchant_id=merchant_id, status="completed", current_step="completed", report=old_report, engine_version="jianyin-degeo-v8.0", total=1, done=1)
        db.add(job)
        db.flush()
        task = DegeoTask(
            merchant_id=merchant_id,
            job_id=job.id,
            abc="A",
            action_type="add_schema",
            scene="品牌了解",
            fingerprint="A|add_schema|品牌了解|brand",
            title="当时的官网任务",
            description="不要改我",
            status="done",
            extra={"stream": "tech"},
        )
        db.add(task)
        db.commit()
        job_id = job.id
        task_id = task.id
        title_before = task.title
        fetched = client.get(f"/api/degeo/jobs/{job_id}")
        assert fetched.status_code == 200
        body = fetched.json()
        assert body["historic"] is True
        assert body["rerun"] is False
        assert body["legacy_report"] is True
        assert "不是重新跑" in body["presentation_note"]
        assert body["report"]["sections"]["knowledge_gaps"][0]["verdict"] == "covered"
        assert "merchant_view" not in body["report"]
        again = client.get(f"/api/degeo/tasks/{task_id}") if False else client.get("/api/degeo/tasks", params={"merchant_id": merchant_id, "job_id": job_id})
        rows = again.json()
        assert rows[0]["title"] == title_before
        assert rows[0]["status"] == "done"
        assert rows[0]["description"] == "不要改我"
    finally:
        db.close()
        _purge(merchant_id)


def test_replay_export_synthetic_payload_does_not_need_db() -> None:
    payload = {
        "export": {"valid_n": 2, "scene_count": 1, "task_count": 1},
        "job": {"id": "job-legacy", "status": "completed", "engine_version": "jianyin-degeo-v8.0"},
        "report": {"sections": {"geo_overview": {"merchant": {"name": "测试回放夹具"}}}},
        "evidence_sources": {
            "page_passages": [
                {"id": "p1", "content": "员工总数超过一万人，拓展到海外销售代理。", "source_url": "https://example.test/about", "source_class": "official_site"}
            ],
            "knowledge_items": [{"id": "k1", "kind": "brand_name", "content": "品牌文化手册标题", "source_url": "https://example.test/culture", "source_class": "official_site"}],
            "monitor_runs": [{"id": "m1", "status": "succeeded", "web_search": True}],
        },
        "runs": [
            {
                "question_text": "测试回放夹具口碑怎么样？",
                "scene": "品牌了解",
                "verdict": "covered",
                "merchant_headline": "该场景已有官网与知识库证据",
                "judge": {"label": "unknown"},
                "dual_evidence": {"match_site_score": 0.6, "match_kb_score": 0.4, "fact_site": True, "fact_kb": True, "site_kind": "passage", "kb_kind": "brand_name"},
                "actions": [{"type": "add_schema", "abc": "A", "title": "官网技术：Schema.org", "stream": "tech"}],
                "diagnosis": {"ok": True, "exposure": {"valid_n": 2}, "checks": [{"key": "schema", "title": "Schema.org", "status": "warn", "score": 0, "max_score": 14}]},
            }
        ],
        "tasks": [{"id": "t1", "abc": "A", "action_type": "add_schema", "scene": "品牌了解", "title": "官网技术：Schema.org", "fingerprint": "A|add_schema|品牌了解|brand", "status": "pending", "description": "旧任务"}],
        "diagnosis": {"rule_version": "jianyin-geo-tech-v1", "score": 70, "checks": []},
    }
    out = replay_export(payload, merchant_name="测试回放夹具")
    assert out["not_a_full_rerun"] is True
    assert out["scenarios"][0]["old"]["verdict"] == "covered"
    assert out["scenarios"][0]["replay"]["verdict"] in {"theme_only", "insufficient"}
    assert out["old_tasks_preserved"][0]["preserved"] is True
    assert out["old_tasks_preserved"][0]["title"] == "官网技术：Schema.org"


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


def test_layer_evidence_distinguishes_rejected_from_empty() -> None:
    empty = _layer_evidence("", kind=None, url=None, reject=[], supports_fact=False, sufficient=False, retrieved=False)
    assert empty["retrieved"] is False
    assert empty["role"] == "empty"
    assert empty["excerpt"] == ""
    assert empty["supports_claim"] is False
    rejected = _layer_evidence(
        "杭州竞争力百强企业，荣获模范集体。",
        kind="passage",
        url="https://example.test/honors",
        reject=["荣誉或奖项单独出现不是消费者口碑"],
        supports_fact=False,
        sufficient=False,
        retrieved=True,
    )
    assert rejected["retrieved"] is True
    assert rejected["role"] == "rejected"
    assert rejected["supports_claim"] is False
    assert "荣获" in rejected["excerpt"]
    assert "暂无可用证据" not in rejected["excerpt"]
    assert "未采纳" in rejected["note"]
    supports = _layer_evidence(
        "主要产品包括装饰开关、转换器与轨道插座。",
        kind="products",
        url="https://example.test/products",
        reject=[],
        supports_fact=True,
        sufficient=True,
        retrieved=True,
    )
    assert supports["role"] == "supports"
    assert supports["supports_claim"] is True


def test_monitor_sample_scopes_keep_platform_sets_distinct() -> None:
    none = monitor_sample_scopes({"valid_n": 4, "unconfigured_platforms": [], "batch_id": "b1"})
    assert none == []
    no_valid = monitor_sample_scopes({"valid_n": 0, "unconfigured_platforms": [], "batch_id": ""})
    assert [item["slot"] for item in no_valid] == ["no_valid|all"]
    assert "不建议直接付费" in no_valid[0]["claim"]
    linked = monitor_sample_scopes({"valid_n": 0, "pooled_valid_n": 4, "unlinked_n": 4, "unconfigured_platforms": [], "batch_id": ""})
    assert [item["kind"] for item in linked] == ["link_history"]
    assert "不建议直接付费补测" in linked[0]["claim"]
    assert "同文候选不能写成原历史题 ID" in linked[0]["claim"]
    qwen = monitor_sample_scopes({"valid_n": 0, "unconfigured_platforms": ["qwen-web-search"], "batch_id": "b1"})
    doubao = monitor_sample_scopes({"valid_n": 0, "unconfigured_platforms": ["doubao-web-search"], "batch_id": "b1"})
    assert qwen[0]["slot"] != doubao[0]["slot"]
    mixed = monitor_sample_scopes({"valid_n": 2, "unconfigured_platforms": ["qwen-web-search"], "batch_id": "b1"})
    assert [item["kind"] for item in mixed] == ["unconfigured", "below_n_min"]


def test_passages_are_available_but_incomplete_not_no_crawl() -> None:
    subset = site_coverage_state(
        {"status": "never", "pages_ok": 0, "max_pages": 10},
        {"passages": 2, "item_total": 0},
        [{"dual_evidence": {"site_n": 2}}],
    )
    assert subset["no_crawl"] is False
    assert subset["state"] == "subset"
    assert "暂无可用官网采集" not in subset["line"]
    assert "已爬子集" in subset["line"]
    empty = site_coverage_state({"status": "never", "pages_ok": 0}, {"passages": 0}, [])
    assert empty["no_crawl"] is True
    assert "暂无可用官网采集" in empty["line"]
    report = build_report(
        merchant={"name": "测试口碑夹具"},
        crawl={"status": "never", "pages_ok": 0, "max_pages": 10},
        knowledge={"passages": 2, "item_total": 1},
        diagnosis={"ok": True, "score": 70, "disclaimer": "诊断分不是推荐率。"},
        visibility={"valid_n": 0},
        paired={},
        runs=[{"dual_evidence": {"site_n": 2}, "verdict": "insufficient", "scene": "口碑与评价"}],
        tasks=[],
        excerpts=[],
        pipeline=[],
        tools_used=[],
    )
    conclusions = " ".join(report["merchant_view"]["conclusions"])
    assert "暂无可用官网采集" not in conclusions
    assert "已采集到官网摘录" in conclusions
    assert report["sections"]["site_coverage"]["state"] == "subset"
    assert report["sections"]["geo_overview"]["quality"]["available"] is True


def test_monitor_sample_cards_merge_origin_scenes_not_batches() -> None:
    merchant_id = _merchant("测试监测合并", "https://monitor-merge.example.test/")
    db = SessionLocal()
    try:
        library_id, _ = _library(merchant_id, pages_ok=0)
        _passage(library_id, merchant_id, "品牌简介与荣誉证书。", "about")
        job_all = DegeoJob(merchant_id=merchant_id, status="running", current_step="running")
        job_batch = DegeoJob(merchant_id=merchant_id, status="running", current_step="running")
        db.add_all([job_all, job_batch])
        db.commit()
        payload_rep = {
            "merchant_id": merchant_id,
            "question_text": "测试口碑夹具口碑怎么样？",
            "scene": "口碑与评价",
            "judge": {"scene_kind": "reputation"},
            "dual_evidence": {"claim_class": "reputation"},
            "diagnosis": {"exposure": {"merchant_observation": "暂无有效监测样本"}},
            "actions": [
                {
                    "type": "add_monitor_sample",
                    "abc": "C",
                    "title": "补充有效监测样本",
                    "claim": "监测 succeeded 样本不足。",
                    "stream": "monitor",
                    "group": "investigate",
                    "priority": 12,
                    "monitor_scope": "no_valid|all",
                    "evidence_ids": [],
                }
            ],
        }
        payload_prod = {
            **payload_rep,
            "question_text": "测试口碑夹具有哪些产品？",
            "scene": "产品了解",
            "judge": {"scene_kind": "products"},
            "dual_evidence": {"claim_class": "products"},
        }
        first = upsert_from_run(db, payload_rep, job_all.id)
        second = upsert_from_run(db, payload_prod, job_all.id)
        assert first[0].id == second[0].id
        extra = second[0].extra or {}
        assert extra["contributing_questions"] == ["测试口碑夹具口碑怎么样？", "测试口碑夹具有哪些产品？"]
        assert extra["contributing_scenes"] == ["口碑与评价", "产品了解"]
        assert extra["job_ids"] == [job_all.id]
        assert first[0].title == "补充有效监测样本"
        payload_batch = {
            **payload_rep,
            "actions": [{**payload_rep["actions"][0], "monitor_scope": "no_valid|batch-b"}],
        }
        other = upsert_from_run(db, payload_batch, job_batch.id)
        assert other[0].id != first[0].id
        assert other[0].fingerprint != first[0].fingerprint
        frozen_title = first[0].title
        frozen_desc = first[0].description
        first[0].status = "done"
        db.add(first[0])
        db.commit()
        later = upsert_from_run(db, {**payload_prod, "question_text": "后来又跑一次产品问句"}, job_all.id)
        assert later[0].id == first[0].id
        assert later[0].status == "done"
        assert later[0].title == frozen_title
        assert later[0].description == frozen_desc
        assert "后来又跑一次产品问句" in (later[0].extra or {}).get("contributing_questions")
        qwen = {
            **payload_rep,
            "question_text": "口碑问句",
            "actions": [
                {
                    **payload_rep["actions"][0],
                    "monitor_scope": "unconfigured:qwen-web-search|all",
                    "unconfigured_platforms": ["qwen-web-search"],
                    "claim": "监测平台未配置：qwen-web-search。",
                }
            ],
        }
        doubao = {
            **payload_rep,
            "question_text": "产品问句",
            "scene": "产品了解",
            "actions": [
                {
                    **payload_rep["actions"][0],
                    "monitor_scope": "unconfigured:doubao-web-search|all",
                    "unconfigured_platforms": ["doubao-web-search"],
                    "claim": "监测平台未配置：doubao-web-search。",
                }
            ],
        }
        qwen_row = upsert_from_run(db, qwen, job_all.id)[0]
        doubao_row = upsert_from_run(db, doubao, job_all.id)[0]
        assert qwen_row.id != doubao_row.id
        assert "qwen-web-search" in (qwen_row.extra or {}).get("unconfigured_platforms")
        assert "doubao-web-search" in (doubao_row.extra or {}).get("unconfigured_platforms")
        listed = client.get("/api/degeo/tasks", params={"merchant_id": merchant_id, "job_id": job_all.id}).json()
        sample_titles = [row["title"] for row in listed if row["title"] == "补充有效监测样本"]
        assert fingerprint("C", "add_monitor_sample", "__monitor__", "no_valid|all") in {row["fingerprint"] for row in listed}
        assert len([row for row in listed if row["fingerprint"].endswith("no_valid|all")]) == 1
        assert any("qwen-web-search" in (row.get("fingerprint") or "") for row in listed)
        assert any("doubao-web-search" in (row.get("fingerprint") or "") for row in listed)
        assert sample_titles
    finally:
        db.close()
        _purge(merchant_id)


def test_batch_id_text_and_family_boundaries() -> None:
    merchant_id = _merchant("测试口径隔离", "https://degeo-windows.example.test/")
    q = "有哪些服务？"
    qid = _question(merchant_id, q, "brand")
    db = SessionLocal()
    try:
        first, second = [MonitorBatch(merchant_id=merchant_id, status="completed") for _ in range(2)]
        db.add_all([first, second])
        db.flush()
        for batch, question_id, platform, web, family in (
            (first, None, "qwen-web-search", True, None),
            (first, None, "doubao-web-search", True, None),
            (second, qid, "qwen-web-search", True, "brand_direct"),
            (second, qid, "doubao-web-search", False, "organic"),
        ):
            db.add(MonitorRun(merchant_id=merchant_id, batch_id=batch.id, question_id=question_id,
                              prompt_text=q, platform=platform, web_search=web, status="succeeded",
                              evidence={"question_snapshot": {"family": family, "question_type": "brand"} if family else {},
                                        "mention": not web, "positive": not web, "cited": True, "official_cite": False}))
        db.commit()
        assert not _questions_for_job(db, merchant_id, first.id)
        assert paired_compare_tool(db, merchant_id)["paired_n"] == 0
        assert diagnose_exposure(db, merchant_id, None, q)["valid_n"] == 0
        assert diagnose_exposure(db, merchant_id, qid, q, batch_id=first.id)["valid_n"] == 0
        exposure = diagnose_exposure(db, merchant_id, qid, q)
        assert exposure["valid_n"] == 1 and exposure["pooled_valid_n"] == 3
        assert exposure["mention_n"] == exposure["cite_n"] == 0
        assert exposure["offline_succeeded_n"] == 1
        vis = summarize_visibility(db, merchant_id)
        assert vis["valid_n"] == 3 and vis["unlinked_n"] == 2
        slices = {row["label"]: row for row in vis["segments"]}
        assert slices["品牌直问"]["valid_n"] == 1
        assert slices["品牌口径未知"]["valid_n"] == 2
        assert slices["自然问句"]["recommend_rate"] is None
        assert slices["品牌直问"]["recommend_rate"] == 0
        response = client.post("/api/degeo/jobs", json={"merchant_id": merchant_id, "batch_id": first.id, "wait": True}).json()
        assert response["total"] == 0 and response["task_count"] == 0
        scope = response["report"]["merchant_view"]["monitor_scope"]
        assert scope["valid_n"] == scope["unlinked_n"] == 2
        assert scope["offline_succeeded_n"] == 0
        assert client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question": "覆盖题库的自由提问"}).json()["runs"][0]["question_id"] is None
        db.expire_all()
        assert db.get(MonitorQuestion, qid).intent_p == ""
    finally:
        db.close()
        _purge(merchant_id)


def test_retrieval_miss_checks_item_identity_even_after_retry(monkeypatch) -> None:
    merchant_id = _merchant("测试检索漏召", "https://degeo-miss.example.test/")
    try:
        library_id, _ = _library(merchant_id)
        _passage(library_id, merchant_id, "客服电话 400-010-1000。", "contact")
        with SessionLocal() as db:
            db.add(KnowledgeItem(library_id=library_id, kind="contact", content="客服电话 400-010-1000。",
                                 review_status="confirmed", freshness_status="fresh", source_class="manual"))
            db.commit()
        def unrelated(*args, **kwargs):
            return {"hits": [{"id": "other", "layer": "kb", "content": "客服电话是多少？"}], "evidence_ids": []}
        monkeypatch.setattr("app.degeo.planner.search_knowledge", unrelated)
        monkeypatch.setattr("app.degeo.retrieve.search_knowledge", unrelated)
        run = client.post("/api/degeo/run", json={"merchant_id": merchant_id, "question": "客服电话是多少？"}).json()["runs"][0]
        assert run["retrieve_calls"] > 1
        assert run["judge"]["verdict"] == "retrieve_gap"
        assert run["judge"]["sufficient"] and run["judge"]["next_action"] == "act"
        assert any(action["type"] == "clarify_entity" and action["abc"] == "B" for action in run["actions"])
        assert all(action["abc"] != "A" for action in run["actions"])
    finally:
        _purge(merchant_id)


def test_missing_site_task_persists_site_change_contract() -> None:
    merchant_id = _merchant("测试任务契约", "https://degeo-contract.example.test/", "零售")
    try:
        library_id, _ = _library(merchant_id)
        _passage(library_id, merchant_id, "公司荣誉与发展历程。", "history")
        with SessionLocal() as db:
            db.add(KnowledgeItem(
                library_id=library_id, kind="products", content="ZX-170 是轨道插座。",
                review_status="confirmed", freshness_status="fresh", source_class="manual",
                trust_status="manual", source_url="https://example.test/manual",
            ))
            db.commit()
        _question(merchant_id, "型号 ZX-170 对应什么产品？", "product_rec")
        job = client.post("/api/degeo/jobs", json={"merchant_id": merchant_id, "wait": True}).json()
        publish = next(item for item in client.get("/api/degeo/tasks", params={"merchant_id": merchant_id}).json()
                       if item["action_type"] == "publish_on_site")
        change = publish["site_change"]
        assert change["schema"] == "site-change-v1"
        assert change["target_url"] is None and change["target_region"] == "待定位"
        assert change["auto_publish"] is False
        assert change["original_facts"] and change["evidence_sources"] and change["review_status"]
        assert change["objective"] and change["implementation_conditions"] and change["acceptance_criteria"]
        assert publish["abc"] == "A"
        assert job["task_count"] >= 1
    finally:
        _purge(merchant_id)


def test_merge_preserves_peak_and_run_local_references_across_jobs() -> None:
    merchant_id = _merchant("测试贡献来源", "https://degeo-merge-score.example.test/")
    db = SessionLocal()
    try:
        jobs = [DegeoJob(merchant_id=merchant_id, status="running", current_step="running") for _ in range(2)]
        db.add_all(jobs)
        db.commit()
        for index, score in enumerate((8, 36, 8)):
            payload = {
                "merchant_id": merchant_id, "scene": "口碑与评价", "question_text": f"问题{index}",
                "judge": {"scene_kind": "reputation"},
                "evidence": [{"id": "E1", "table": "page_passages", "row_id": f"source{index}"}],
                "actions": [{"type": "investigate", "abc": "C", "claim": f"依据{index}",
                             "priority": score, "evidence_ids": ["E1"]}],
            }
            saved = upsert_from_run(db, payload, jobs[int(index == 2)].id)
        assert saved[0].priority == 36
        all_tasks = client.get("/api/degeo/tasks", params={"merchant_id": merchant_id}).json()
        assert len(all_tasks) == 1
        task = all_tasks[0]
        assert task["priority"] == 36 and task["description"] == "依据1"
        assert sorted(row["priority"] for row in task["contributions"]) == [8, 8, 36]
        assert set(task["evidence_refs"]) == {f"page_passages:source{i}" for i in range(3)}
        scoped = client.get("/api/degeo/tasks", params={"merchant_id": merchant_id, "job_id": jobs[1].id}).json()[0]
        assert scoped["priority"] == 8
        assert scoped["contributing_questions"] == ["问题2"]
        assert scoped["evidence_refs"] == ["page_passages:source2"]
    finally:
        db.close()
        _purge(merchant_id)
