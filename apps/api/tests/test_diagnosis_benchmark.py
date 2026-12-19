"""Check the frozen observations and, only in an isolated worker, exercise the actual rules."""

import json
import os
import subprocess
import sys

import pytest

from scripts import benchmark_diagnosis as bench


def record(name="after"):
    return json.loads((bench.FIXTURE / (name + ".json")).read_text(encoding="utf-8"))


def test_archived_counts_and_zero_denominators():
    before, after = record("before"), record()
    assert (before["inputs_hash"], before["gold_hash"]) == (after["inputs_hash"], after["gold_hash"])
    assert bench.replay(before)["full"]["diagnosis_accuracy"] == bench.ratio(24, 28)
    assert before["summary"]["full"]["wrong_ids"] == ["d25"]
    assert bench.ratio(0, 0)["rate"] is None
    groups = bench.replay(after)
    manual = {
        # correct, abstained, wrong suggestions, total suggestions, retrieved KB, accepted site + KB
        "full": (27, 12, 0, 3, 11, 21),
        "no_route": (27, 12, 0, 3, 11, 21),
        "no_graph": (24, 12, 0, 2, 7, 21),
        "no_fact_check": (20, 4, 5, 8, 11, 22),
    }
    for method, (correct, abstained, wrong, total, kb, matched) in manual.items():
        scores = groups[method]
        assert scores["diagnosis_accuracy"] == bench.ratio(correct, 28)
        assert scores["abstention"] == bench.ratio(abstained, 28)
        assert scores["wrong_site_proposals"] == bench.ratio(wrong, total)
        assert scores["internal_intervention"] == bench.ratio(0, 8)
        assert scores["kb_recall"] == bench.ratio(kb, 13)
        assert scores["evidence_coverage"] == bench.ratio(matched, 25)
        assert [row["retrieved"] for row in before["traces"][method]] == [
            row["retrieved"] for row in after["traces"][method]]


def test_scoring_includes_abstentions_and_incorrect_proposals():
    data = bench.load_inputs()
    gold = bench.gold_for(data)
    traces = record()["traces"]
    row = next(row for row in traces["full"] if row["id"] == "d08")
    assert row["retrieved"] == [] and row["verdict"] == "retrieve_gap"
    row["actions"] = [{"type": "publish_on_site", "evidence": ["b12"]}]
    result = bench.summarize(data, gold, traces)["full"]
    assert result["wrong_ids"] == ["d08"]
    assert result["internal_intervention"] == bench.ratio(1, 8)
    assert result["errors"] == [{"id": "d06", "expected": "covered", "predicted": "insufficient"}]
    assert "d06" in result["abstained_ids"]


@pytest.mark.parametrize("change", ["missing", "duplicate", "other_merchant", "late_row", "gate", "retrieval"])
def test_unmatched_or_confounding_evidence_rejected(change):
    data = bench.load_inputs()
    traces = record()["traces"]
    if change == "missing":
        traces["full"].pop()
    elif change == "duplicate":
        traces["full"][1] = traces["full"][0]
    elif change == "other_merchant":
        traces["full"][0]["retrieved"] = ["e11"]
    elif change == "late_row":
        traces["full"][7]["retrieved"] = ["b12"]
    elif change == "gate":
        traces["no_graph"][0]["selected"] = []
    else:
        traces["no_fact_check"][0]["retrieved"] = []
    with pytest.raises(ValueError):
        bench.summarize(data, bench.gold_for(data), traces)


def test_archive_rejects_changed_aggregate_and_fixture():
    saved = record()
    saved["summary"]["full"]["diagnosis_accuracy"]["n"] = 28
    saved["record_hash"] = bench.digest({k: v for k, v in saved.items() if k != "record_hash"})
    with pytest.raises(ValueError, match="summary mismatch"):
        bench.replay(saved)
    saved["inputs_hash"] = "0" * 64
    saved["record_hash"] = bench.digest({k: v for k, v in saved.items() if k != "record_hash"})
    with pytest.raises(ValueError, match="drift"):
        bench.replay(saved)


def test_separate_inputs_and_offline_guard(monkeypatch, tmp_path):
    data = bench.load_inputs()
    data["questions"][0]["verdict"] = "covered"
    (tmp_path / "inputs.json").write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(bench, "FIXTURE", tmp_path)
    with pytest.raises(ValueError, match="labeled query"):
        bench.load_inputs()
    monkeypatch.delenv("GEO_ISOLATED", raising=False)
    with pytest.raises(ValueError, match="disposable"):
        bench.measure()


def test_replay_needs_only_standard_library(tmp_path):
    result = subprocess.check_output([sys.executable, "-I", "-S", bench.__file__, "--replay",
                                      str(bench.FIXTURE / "before.json")], cwd=tmp_path)
    assert json.loads(result)["full"]["wrong_site_proposals"] == bench.ratio(1, 4)


@pytest.mark.skipif(os.getenv("GEO_ISOLATED") != "1", reason="run scripts/isolated_check.py for disposable DB")
def test_live_prediction_uses_documents_only_and_restores_gate(monkeypatch):
    from app.db import SessionLocal
    from app.degeo import evidence, tools
    from app.models import Merchant

    def forbidden(*args, **kwargs):
        raise AssertionError("labels, provider tools and a second search must not influence predictions")

    original = (evidence._doc_payload, evidence.evaluate_layers)
    monkeypatch.setattr(bench, "gold_for", forbidden)
    monkeypatch.setattr(tools, "search_knowledge", forbidden)
    data = bench.load_inputs()
    for n, q in enumerate(data["questions"]):
        q["id"] = f"blind-{n}"
    with SessionLocal() as db:
        traces = bench.observe(db, data)
        db.rollback()
        assert not db.get(Merchant, bench.uid("a"))
    assert (evidence._doc_payload, evidence.evaluate_layers) == original
    expected = record()
    for method in bench.METHODS:
        observations = traces[method]
        assert len(observations) == 28
        assert not any(a["type"] == "publish_on_site" for n in (7, 15, 18, 19) for a in observations[n]["actions"])
        if expected["sources"] == bench.sources():
            for actual, archived in zip(observations, expected["traces"][method], strict=True):
                assert actual == {**archived, "id": actual["id"]}
    assert all(traces["full"][n]["next_action"] == "abstain" for n in (20, 22, 24))
    assert traces["no_route"][0]["channel"] == "fixed_graph_hybrid"
    assert all(r["channel"] not in ("graph", "combined") for r in traces["no_graph"])
