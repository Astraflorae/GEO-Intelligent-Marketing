from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import settings
from app.db import SessionLocal
from app.diagnosis.rules import RULE_VERSION
from app.main import app
from datetime import datetime, timezone

from app.models import DiagnosisReport, MonitorBatch, MonitorRun

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _purge(merchant_id: str) -> None:
    db = SessionLocal()
    try:
        db.execute(text("delete from monitor_runs where merchant_id = :id"), {"id": merchant_id})
        db.execute(text("delete from monitor_batches where merchant_id = :id"), {"id": merchant_id})
        db.execute(text("delete from diagnosis_reports where merchant_id = :id"), {"id": merchant_id})
        db.execute(text("delete from knowledge_items where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
        db.execute(text("delete from knowledge_libraries where merchant_id = :id"), {"id": merchant_id})
        db.execute(text("delete from merchants where id = :id"), {"id": merchant_id})
        db.commit()
    finally:
        db.close()


def _merchant(name: str, site: str) -> str:
    created = client.post("/api/merchants", json={"name": name, "site": site, "industry": "餐饮", "city": "杭州", "competitors": []})
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _report(merchant_id: str, url: str, score: int) -> str:
    db = SessionLocal()
    try:
        row = DiagnosisReport(
            merchant_id=merchant_id,
            requested_url=url,
            final_url=url,
            status="completed",
            current_step="完成",
            score=score,
            band="good" if score >= 70 else "warn",
            band_label="良好" if score >= 70 else "需改进",
            rule_version=RULE_VERSION,
            extract_mode="static",
            summary="隔离测试报告。这是 GEO 技术诊断评分，不等于真实 AI 推荐率。",
        )
        db.add(row)
        db.commit()
        return row.id
    finally:
        db.close()


def test_diagnosis_list_does_not_leak_across_merchants() -> None:
    nanshan = _merchant("隔离南山茶事", "https://nanshan-isolation.example.test/")
    gongniu = _merchant("隔离公牛集团", "https://gongniu-isolation.example.test/")
    try:
        nanshan_report = _report(nanshan, "https://nanshan-isolation.example.test/", 41)
        gongniu_report = _report(gongniu, "https://gongniu-isolation.example.test/", 70)
        scoped = client.get("/api/diagnosis/reports", params={"merchant_id": nanshan})
        assert scoped.status_code == 200
        rows = scoped.json()
        ids = {item["id"] for item in rows}
        assert nanshan_report in ids
        assert gongniu_report not in ids
        assert all(item["merchant_id"] == nanshan for item in rows)
        assert all(item["score"] != 70 or item["id"] == nanshan_report for item in rows)
        other = client.get("/api/diagnosis/reports", params={"merchant_id": gongniu}).json()
        assert {item["id"] for item in other} >= {gongniu_report}
        assert all(item["merchant_id"] == gongniu for item in other)
        mixed = client.get("/api/diagnosis/reports").json()
        mixed_ids = {item["id"] for item in mixed}
        assert nanshan_report in mixed_ids
        assert gongniu_report in mixed_ids
    finally:
        _purge(nanshan)
        _purge(gongniu)


def test_hybrid_search_with_merchant_id_does_not_use_sibling_example_test_hosts() -> None:
    from app.db import SessionLocal
    from app.degeo.tools import search_knowledge
    from app.models import KnowledgeItem, KnowledgeLibrary

    nanshan = _merchant("隔离检索南山", "https://nanshan-search.example.test/")
    gongniu = _merchant("隔离检索公牛", "https://gongniu-search.example.test/")
    db = SessionLocal()
    try:
        for merchant_id, content in ((nanshan, "南山茶事只卖茶饮。"), (gongniu, "主要产品包括装饰开关、转换器与轨道插座。")):
            library = KnowledgeLibrary(merchant_id=merchant_id)
            db.add(library)
            db.flush()
            db.add(KnowledgeItem(library_id=library.id, kind="products", content=content, evidence=content, source_class="official_site"))
        db.commit()
        hits = search_knowledge(db, nanshan, "有哪些主要产品？")["hits"]
        leaked = [hit for hit in hits if "装饰开关" in (hit.get("content") or "")]
        assert leaked == []
        nanshan_hits = search_knowledge(db, nanshan, "南山茶事只卖茶饮")["hits"]
        assert any("茶饮" in (hit.get("content") or "") for hit in nanshan_hits)
    finally:
        db.close()
        _purge(nanshan)
        _purge(gongniu)


def test_knowledge_and_overview_keep_merchant_query() -> None:
    nanshan = _merchant("隔离南山知识", "https://nanshan-lib.example.test/")
    gongniu = _merchant("隔离公牛知识", "https://gongniu-lib.example.test/")
    try:
        library = client.get("/api/knowledge/library", params={"merchant_id": nanshan})
        assert library.status_code == 200
        assert library.json()["merchant_id"] == nanshan
        overview = client.get("/api/monitoring/overview", params={"merchant_id": nanshan})
        assert overview.status_code == 200
        charts = client.get("/api/monitoring/charts", params={"merchant_id": gongniu})
        assert charts.status_code == 200
        nanshan_metrics = overview.json()["metrics"]
        gongniu_overview = client.get("/api/monitoring/overview", params={"merchant_id": gongniu}).json()["metrics"]
        if nanshan_metrics.get("valid_n") or gongniu_overview.get("valid_n"):
            assert nanshan_metrics != gongniu_overview or nanshan_metrics.get("scope", {}).get("merchant_id") == nanshan
    finally:
        _purge(nanshan)
        _purge(gongniu)


def _seed_web_runs(merchant_id: str, *, count: int, positive: bool, created_at: datetime) -> str:
    db = SessionLocal()
    try:
        batch = MonitorBatch(
            merchant_id=merchant_id,
            status="completed",
            current_step="完成",
            total=count,
            done=count,
            created_at=created_at,
        )
        db.add(batch)
        db.flush()
        for index in range(count):
            db.add(
                MonitorRun(
                    batch_id=batch.id,
                    merchant_id=merchant_id,
                    prompt_text=f"隔离监测问句 {index + 1}",
                    platform="qwen-web-search",
                    model="qwen",
                    kind="web_search_api",
                    web_search=True,
                    search_requested=True,
                    search_executed=True,
                    status="succeeded",
                    answer="隔离样本。",
                    evidence={
                        "mention": True,
                        "positive": positive,
                        "first_recommend": positive,
                        "official_cite": False,
                        "family": "organic",
                        "scoring_version": "v7.1-explicit-recommend",
                    },
                    created_at=created_at,
                )
            )
        db.commit()
        return batch.id
    finally:
        db.close()


def test_overview_and_charts_filter_by_merchant_samples() -> None:
    tea = _merchant("隔离可见性茶饮", "https://tea-overview.example.test/")
    bakery = _merchant("隔离可见性烘焙", "https://bakery-overview.example.test/")
    try:
        _seed_web_runs(tea, count=8, positive=True, created_at=datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc))
        _seed_web_runs(bakery, count=3, positive=False, created_at=datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc))
        tea_overview = client.get("/api/monitoring/overview", params={"merchant_id": tea}).json()
        bakery_overview = client.get("/api/monitoring/overview", params={"merchant_id": bakery}).json()
        all_overview = client.get("/api/monitoring/overview").json()
        tea_charts = client.get("/api/monitoring/charts", params={"merchant_id": tea}).json()
        bakery_charts = client.get("/api/monitoring/charts", params={"merchant_id": bakery}).json()
        all_charts = client.get("/api/monitoring/charts").json()
        tea_metrics = tea_overview["historical"]["metrics"]
        bakery_metrics = bakery_overview["historical"]["metrics"]
        all_metrics = all_overview["historical"]["metrics"]
        assert tea_metrics["valid_n"] == 8
        assert bakery_metrics["valid_n"] == 3
        assert tea_metrics["valid_n"] != bakery_metrics["valid_n"]
        assert tea_metrics["visibility_score"] != bakery_metrics["visibility_score"]
        assert tea_metrics["scope"]["merchant_id"] == tea
        assert bakery_metrics["scope"]["merchant_id"] == bakery
        assert tea_overview["latest_batch"]["merchant_id"] == tea
        assert bakery_overview["latest_batch"]["merchant_id"] == bakery
        assert tea_overview["latest_batch"]["id"] != bakery_overview["latest_batch"]["id"]
        assert tea_charts["funnel"]["valid_n"] == 8
        assert bakery_charts["funnel"]["valid_n"] == 3
        assert tea_charts["scope"]["merchant_id"] == tea
        assert bakery_charts["scope"]["merchant_id"] == bakery
        tea_days = {row["date"] for row in tea_charts["trends"]}
        bakery_days = {row["date"] for row in bakery_charts["trends"]}
        assert tea_days != bakery_days
        assert all_metrics["valid_n"] >= tea_metrics["valid_n"] + bakery_metrics["valid_n"]
        assert all_charts["funnel"]["valid_n"] >= 11
        assert all_charts["draw_trend"] is False
        assert all_charts["trends"] == []
        assert all_overview["comparability"]["kind"] == "all_merchants"
        assert any("全部商家" in item for item in all_overview["comparability"]["reasons"])
        assert tea_charts["draw_trend"] is False
        assert bakery_charts["draw_trend"] is False
        assert {row["merchant_id"] for row in tea_overview["batches"]} == {tea}
        assert {row["merchant_id"] for row in bakery_overview["batches"]} == {bakery}
        assert "上海" in (tea_overview["batches"][0].get("label") or "")
        assert all_overview["metrics"]["valid_n"] != tea_metrics["valid_n"] or all_overview["metrics"]["valid_n"] != bakery_metrics["valid_n"]
    finally:
        _purge(tea)
        _purge(bakery)
