from alembic import command
from alembic.config import Config

from app.db import SessionLocal
from app.degeo.actions import rank_actions, score_action
from app.degeo.experiments.baselines import dk_gap_label, single_layer_label
from app.degeo.experiments.metrics import confusion, summarize_runs
from app.degeo.experiments.runner import cleanup_fixture_merchants, run_suite
from app.degeo.judge import classify_gap
from app.diagnosis.rules import POINTS

def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def test_metrics_split_real_and_synthetic() -> None:
    rows = [
        {"source": "synthetic", "gold_label": "crawl_gap", "pred_label": "crawl_gap", "gold_sufficient": False, "pred_sufficient": False, "pred_actions": [{"type": "recrawl", "evidence_ids": ["E1"]}], "retrieve_calls": 1, "latency_ms": 10, "next_action": "act"},
        {"source": "synthetic", "gold_label": "extract_gap", "pred_label": "missing_site", "gold_sufficient": True, "pred_sufficient": True, "pred_actions": [{"type": "fix_extract", "evidence_ids": ["E2"]}], "retrieve_calls": 1, "latency_ms": 12, "next_action": "act"},
        {"source": "real_labeled", "gold_label": "unknown", "pred_label": "unknown", "gold_sufficient": True, "pred_sufficient": True, "pred_actions": [{"type": "do_not_act", "evidence_ids": []}], "retrieve_calls": 1, "latency_ms": 8, "next_action": "diagnose"},
        {"source": "real_labeled", "gold_label": "unknown", "pred_label": "unknown", "gold_sufficient": True, "pred_sufficient": False, "pred_actions": [{"type": "add_schema", "evidence_ids": []}], "retrieve_calls": 2, "latency_ms": 9, "next_action": "act"},
    ]
    metrics = summarize_runs(rows)
    assert "synthetic" in metrics and "real_labeled" in metrics
    assert metrics["synthetic"]["n_rows"] == 2
    assert metrics["real_labeled"]["n_rows"] == 2
    assert metrics["real_labeled"]["bad_repair_rate"] == 0.5
    assert metrics["all"]["uplift_claimed"] is False
    table = confusion([(row["gold_label"], row["pred_label"]) for row in rows])
    assert 0 <= table["macro_f1"] <= 1
    assert 0 <= table["gap_acc"] <= 1


def test_baselines_are_not_degeo() -> None:
    assert dk_gap_label(0.1, 0.9) == "missing_site"
    assert dk_gap_label(0.9, 0.1) == "extract_gap"
    assert single_layer_label(0.9) == "unknown"
    assert single_layer_label(0.1) == "missing_site"
    assert classify_gap(
        crawl={"status": "completed", "pages_ok": 1},
        dual={"match_site_score": 0.1, "match_kb_score": 0.9, "site_n": 1, "kb_n": 1},
        retrieve_score=0.9,
    ) == "missing_site"


def test_action_score_is_recomputable() -> None:
    item = {"scores": {"s": 0.2, "c": 0.4, "e": 0.5, "g": 1.0, "r": 0.0, "k": 0.5, "u": 0.2}}
    value = score_action(item)
    assert value == item["score"]
    ranked = rank_actions(
        [
            {"type": "add_schema", "family": "tech", "scores": {"s": 0.9, "c": 0.2, "e": 0.1, "g": 0, "r": 0, "k": 0.3, "u": 0.1}},
            {"type": "add_https", "family": "tech", "scores": {"s": 0.8, "c": 0.2, "e": 0.1, "g": 0, "r": 0, "k": 0.3, "u": 0.1}},
        ]
    )
    assert ranked[0]["score"] >= ranked[1]["score"]


def test_suite_runs_on_isolated_db() -> None:
    assert POINTS["citability"] == 10
    db = SessionLocal()
    try:
        result = run_suite(db, method="degeo")
        metrics = result["metrics"]
        assert result["live_api"] is False
        assert result["trained"] is False
        assert "synthetic" in metrics
        assert "real_labeled" in metrics
        assert metrics["all"]["n_rows"] >= 8
        assert metrics["all"]["uplift_claimed"] is False
        ids = [row["merchant_id"] for row in result["rows"]]
        cleanup_fixture_merchants(db, ids)
        labels = {row["id"]: row["pred_label"] for row in result["rows"]}
        assert labels["never-crawled"] == "crawl_gap"
        assert labels["failed-crawl"] == "crawl_gap"
        assert labels["price-site-not-kb"] == "extract_gap"
        assert labels["price-kb-not-site"] == "missing_site"
        assert all(row["geo_uplift"] is None for row in result["rows"] if "geo_uplift" in row)
    finally:
        db.close()
