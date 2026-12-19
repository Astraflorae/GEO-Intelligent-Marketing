"""Replay saved local development answers without loading weights or opening a socket."""

import json
from collections import Counter

import pytest

from scripts import benchmark_local_llm as bench


RESULT = bench.OUTPUT / "result.jsonl"
REVIEW = bench.OUTPUT / "review.json"


def test_generation_plan_balanced_unlabelled_and_scoped(monkeypatch):
    original = bench.read_json

    def deny_labels(path):
        assert path.name in {"dining.json", "result_v6.json"}
        return original(path)

    monkeypatch.setattr(bench, "read_json", deny_labels)
    header, tasks = bench.plan()
    assert header["origin"] == "synthetic" and header["split"] == "development"
    assert len(tasks) == 96
    assert Counter(t["method"] for t in tasks[::4]) == {m: 6 for m in bench.METHODS}
    for task in tasks:
        system, user = task["messages"]
        assert system == {"role": "system", "content": bench.INSTRUCTION}
        assert task["qid"] not in user["content"] and task["method"] not in user["content"]
        assert "conflict" not in user["content"] and "relevant" not in user["content"]
        assert len(task["ids"]) <= 3
        if task["method"] == "direct":
            assert not task["ids"] and "资料：\n无\n问题：" in user["content"]
        if task["qid"] == "q04":
            assert user["content"].startswith("当前商家：团月面铺")
    assert "--offline" in bench.FLAGS and bench.HOST == "127.0.0.1"


def test_saved_development_results_recompute_without_runtime(monkeypatch):
    monkeypatch.setattr(bench, "local_server", lambda: pytest.fail("no inference on replay"))
    result = bench.score(RESULT, REVIEW)
    assert bench.digest(result) == "ddc4b0f2a1fee8ad7ef910b4850ade33a9fac2f11a7a925ac8b2efdc078630c7"
    assert bench.digest(bench.read_json(REVIEW)) == "034a3aefb1f436f46a5fcab3c2ba543e59fca3b1e376b134f241e30ced9f259e"
    assert set(result["summary"]) == set(bench.METHODS)
    for method, row in result["summary"].items():
        assert row["n"] == 24 and row["evidence_n"] == 32 and row["conflicts"] == 3
        assert row["context_hits"] == {"direct": 0, "vector": 23, "hybrid": 26, "adaptive": 31}[method]
        assert row["cited_hits"] <= row["context_hits"]
        assert sum(row["assistant_review"].values()) == 24
        assert row["total_tokens"] == row["prompt_tokens"] + row["completion_tokens"] > 0


def rewritten(tmp_path, mutate, *, update_hash=True):
    rows = [json.loads(line) for line in RESULT.read_text(encoding="utf-8").splitlines()]
    mutate(rows)
    if update_hash:
        for row in rows[1:]:
            row.pop("sha256")
            row["sha256"] = bench.digest(row)
    output = tmp_path / "changed.jsonl"
    output.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return output


@pytest.mark.parametrize("mutate", [
    lambda rows: rows.pop(),
    lambda rows: rows[1].update(ids=["a02"]),
    lambda rows: rows[1]["messages"][1].update(content="label leak"),
    lambda rows: rows[1].update(response=rows[2]["response"]),
    lambda rows: rows[2]["response"]["usage"].update(total_tokens=0),
    lambda rows: rows[0]["generation"].update(seed=77),
])
def test_replay_rejects_drift_and_incomplete_or_duplicated_records(tmp_path, mutate):
    with pytest.raises(ValueError):
        bench.score(rewritten(tmp_path, mutate))


def test_failed_request_stays_in_denominator_and_cannot_reuse_review(tmp_path):
    path = rewritten(tmp_path, lambda rows: rows[2].update(response=None, error="TimeoutError"))
    row = bench.score(path)["summary"]["vector"]
    assert row["failures"] == row["usage_missing"] == 1
    assert row["n"] == 24 and row["evidence_n"] == 32
    with pytest.raises(ValueError, match="review"):
        bench.score(path, REVIEW)


def test_bad_or_duplicate_citations_do_not_earn_credit(tmp_path):
    baseline = bench.score(RESULT)["summary"]["vector"]["cited_hits"]
    for refs in ([1, 1], [1, 4], [0, 1]):
        def mutate(rows):
            message = rows[2]["response"]["choices"][0]["message"]
            message["content"] = json.dumps({"status": "可答", "answer": "21:30", "sources": refs})

        row = bench.score(rewritten(tmp_path, mutate))["summary"]["vector"]
        assert row["invalid_citation_rows"] >= 1 and row["cited_hits"] == baseline - 1


def test_raw_hash_format_policy_and_overwrite_protection(tmp_path):
    output = rewritten(tmp_path, lambda rows: rows[2].update(elapsed_ms=1), update_hash=False)
    with pytest.raises(ValueError, match="hash mismatch"):
        bench.score(output)
    with pytest.raises(FileExistsError):
        bench.run(RESULT)
    for reason, content in (("length", "{}"), ("stop", "invalid"), ("stop", "[]")):
        choice = {"finish_reason": reason, "message": {"content": content}}
        assert bench.parse_reply({"choices": [choice]}) is None
