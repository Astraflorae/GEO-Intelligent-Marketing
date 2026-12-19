"""Pure checks for the synthetic development benchmark and its saved traces."""

import copy
import json

import pytest

from scripts import benchmark_retrieval as bench


def record():
    return json.loads((bench.DATA / "result.json").read_text(encoding="utf-8"))


def test_questions_and_predefined_evidence_are_separate():
    data, gold, _ = bench.load_inputs()
    assert data["origin"] == "synthetic" and data["split"] == "development"
    assert (len(data["merchants"]), len(data["evidence"]), len(data["queries"])) == (3, 27, 24)
    assert sum(len(ids) for _, ids in gold.values()) == 32
    for q in data["queries"]:
        assert set(q) <= {"id", "scope", "text"}
        assert q["id"] in gold
        if q.get("scope"):
            assert all(rid.startswith(q["scope"]) for rid in gold[q["id"]][1])


def test_repeats_count_for_latency_only_and_missing_results_are_zero():
    rows = [{"qid": "pair", "evidence": ["x", "other", "third", "y"], "ms": [7, 1, 2]},
            {"qid": "empty", "evidence": [], "ms": [8, 9, 10]}]
    scores = bench.score(rows, {"pair": ("a", {"x", "y"}), "empty": ("b", {"z"})})
    assert scores["accuracy_at_1"] == 0.5
    assert scores["recall_at_3_macro"] == 0.25
    assert scores["all_relevant_at_3"] == 0
    assert scores["relevant_found_at_3"] == 1 and scores["relevant_n"] == 3
    assert scores["n"] == 2 and scores["empty"] == 1 and scores["latency_n"] == 6
    assert scores["p50_ms"] == 7 and scores["p95_ms"] == 10


@pytest.mark.parametrize("path", sorted(bench.DATA.glob("result*.json")), ids=lambda p: p.stem)
def test_saved_measurements_recompute_without_database(path):
    result = json.loads(path.read_text(encoding="utf-8"))
    summary = bench.check_result(result)
    assert set(summary) == set(bench.METHODS)
    assert "graph" not in summary["adaptive_no_graph"]["routes"]
    assert summary["adaptive"]["routes"]["graph"] > 0
    assert all(item["n"] == 24 and item["latency_n"] == 72
               for item in summary.values() if item["status"] != "unavailable")


def test_unavailable_embeddings_never_count_as_vector_scores():
    data, gold, _ = bench.load_inputs()
    traces = record()["traces"]
    traces["vector"] = []
    summary = bench.summarize(traces, data, gold, False)
    assert summary["vector"] == {"status": "unavailable", "n": 0}
    assert summary["hybrid"]["status"] == "without_embeddings"


def test_integrity_and_missing_queries():
    result = record()
    for field in ("model", "sources"):
        changed = copy.deepcopy(result)
        changed[field] = {}
        with pytest.raises(ValueError, match="identity hash mismatch"):
            bench.check_result(changed)
    modified = copy.deepcopy(result)
    modified["traces"]["keyword"][0]["ms"][0] += 1
    with pytest.raises(ValueError, match="hash mismatch"):
        bench.check_result(modified)
    result["summary"]["hybrid"]["top1_correct"] += 1
    with pytest.raises(ValueError, match="recomputation"):
        bench.check_result(result)
    data, gold, _ = bench.load_inputs()
    result["traces"]["keyword"].pop()
    with pytest.raises(ValueError, match="unaccounted"):
        bench.summarize(result["traces"], data, gold, True)


def test_worker_refuses_default_environment(monkeypatch):
    monkeypatch.delenv("GEO_ISOLATED", raising=False)
    with pytest.raises(RuntimeError, match="disposable"):
        bench.measure()
