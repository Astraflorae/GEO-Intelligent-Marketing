"""T10 engineering replay. Only the frozen fictional restaurant matrix is supported."""

import json
import sys
from pathlib import Path

from . import attribution, evaluation, manifest, trial_store
from .dataset import normalized_text, text_hash
from .evaluation import _index, _require, canonical_hash
from .evaluation_io import read_json, read_jsonl
from .reproduction_report import render


VOLATILE = ("trial/journal.jsonl", "trial/summary.json")
TRIAL_FILES = ("trial.json", "plan.json", "audit.jsonl", "contexts.jsonl", "schedule.jsonl",
               "answers.jsonl", "review_tasks.jsonl")


def _write(path, value):
    def line(row):
        return json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"

    content = value if path.suffix == ".md" else (
        "".join(map(line, value)) if path.suffix == ".jsonl" else line(value))
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)


def bind_edits(documents, variants, pending, reviews):
    """Attach pre-written synthetic judgments to the exact generated D and hand-written B."""
    originals = _index(documents, "document_id")
    edits = _index(variants, "document_id", "arm")
    generated = _index(pending, "target_document_id", "arm")
    labels = _index(reviews, "target_document_id", "arm")
    _require(edits.keys() == labels.keys() and generated.keys() == {k for k in edits if k[1] == "D"},
             "missing or extra edit labels")
    repairs = []
    for (doc, arm), variant in sorted(edits.items()):
        label = labels[doc, arm]
        _require(label["kind"] == variant["origin"] == "synthetic" and label["reason"].strip()
                 and label["variant_hash"] == canonical_hash(variant), "stale synthetic edit label")
        before, after = originals[doc]["text"], variant["text"]
        _require(variant["parent_hash"] == text_hash(before) and variant["normalized_text_hash"] == text_hash(after),
                 "edit snapshot drift")
        if arm == "D":
            base = generated[doc, arm]
            _require(base["synthetic"] is True and base["proposal_id"] == variant["proposal_id"]
                     and (base["before"], base["after"]) == (before, after)
                     and [r["claim_id"] for r in base["claims"]] == [r["claim_id"] for r in label["claims"]],
                     "D proposal does not match the reviewed copy")
        else:
            # The B fixture rewrites one whole visible block on each target page.
            _require(arm == "B" and before != after, "expected a hand-written B control")
            base = {"synthetic": True, "target_document_id": doc, "arm": arm, "before": before, "after": after,
                    "action": "edit", "changed_blocks": 1, "schema_changes": 0,
                    "usage": {"input_tokens": 0, "output_tokens": 0, "cost_cny": 0, "latency_ms": None}}
        fields = ("claims", "wrong_entity", "wrong_action", "protected_damage", "effective")
        repairs.append({**base, **{k: label[k] for k in fields}, "edit_review_hash": canonical_hash(label)})
    return repairs


def _stage(result, case, target_ids):
    if result["status"] != "succeeded":
        return "failed"
    if not result["target_rank"]:
        return "retrieval_miss"
    if not target_ids:
        return "context_miss"
    if not case["target_citation"]:
        return "uncited"
    if not case[evaluation.PRIMARY]:
        return "no_support"
    return "supported"


def trace_cases(documents, variants, spec, answers, reviewed, score):
    """Check every actual excerpt against the page used in that cell, including non-targets."""
    originals = {doc: row["text"] for doc, row in _index(documents, "document_id").items()}
    edits = _index(variants, "document_id", "arm")
    responses = _index(answers, "probe_id")
    results = _index(reviewed["results"], "probe_id")
    evidence = _index(reviewed["evidence"], "probe_id")
    cases = _index(score["cases"], "question_id", "arm")
    contexts = _index(spec.contexts, "probe_id")
    rows = []
    for cell in spec.schedule:
        pid, arm = cell["probe_id"], cell["arm"]
        result, response = results[pid], responses[pid]
        case = cases[cell["question_id"], arm]
        target = case["target_document_id"]
        mapping = _index(result["context_map"], "citation_id")
        target_ids = []
        for source in response["actual_sources"]:
            key = source["citation_id"]
            hit = mapping[key]
            doc, start = hit["document_id"], hit["start"]
            if doc == target:
                target_ids.append(key)
            text = edits[doc, arm]["text"] if doc == target and arm != "A" else originals[doc]
            excerpt = normalized_text(text)[start:hit["end"]]
            _require(text_hash(text) == hit["version_hash"] and excerpt.startswith(source["text"]),
                     "prompt excerpt differs from snapshot")
        rows.append({
            **cell, **case, "synthetic": True, "question": contexts[pid]["question"],
            "answer": response.get("answer"), "stage": _stage(result, case, target_ids),
            "actual_target_ids": target_ids, "target_rank": result["target_rank"],
            "claims": evidence[pid]["claims"] if pid in evidence else [],
            **{key: result.get(key) for key in ("index_hash", "background_hash", "target_version_hash",
                                                "response_hash", "task_hash", "review_hash")},
        })
    return rows


def write_packet(folder, spec, demo, inputs, code):
    """Write a new bundle and finally its completion marker. Never resume or overwrite."""
    probe, proposals, variants, pending = demo
    spec.verify()
    _require(spec.plan["experiment_id"] == "fictional-restaurant-trial"
             and spec.settings["adapter"] == "extract_first_sentence_v1" and not spec.replay
             and spec.settings["fail_at"] == 2 and len(spec.schedule) == 18, "unexpected synthetic scenario")
    _require(probe.audit == spec.audit and probe.contexts == spec.contexts, "independent probe mismatch")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    snapshots = folder / "inputs"
    snapshots.mkdir()
    for name, data in inputs.items():
        _require(name == Path(name).name, "invalid input name")
        (snapshots / name).write_bytes(data)
    documents = read_jsonl(snapshots / "documents.jsonl")
    _require(read_json(snapshots / "plan.json") == spec.plan and all(row["origin"] == "synthetic" for row in documents)
             and {d["document_id"]: d["source_url"] for d in documents} == spec.plan["source_urls"],
             "snapshot plan or source catalog mismatch")
    repairs = bind_edits(documents, variants, pending, read_jsonl(snapshots / "edit_reviews.jsonl"))
    run = folder / "trial"
    summary = trial_store.execute(spec, run)
    _require(summary["statuses"] == {"succeeded": 17, "failed": 1}
             and summary["failure_reasons"] == {"injected_simulation_failure": 1}, "unexpected trial outcome")
    answers = read_jsonl(run / "answers.jsonl")
    reviewed = attribution.adjudicate(spec.plan, spec.audit, spec.contexts, answers,
                                      read_jsonl(snapshots / "reviews.jsonl"))
    reviewed["summary"].update(label_origin="identical_synthetic_label_copies", independent_reviewers=0)
    score = evaluation.evaluate(spec.plan, reviewed["results"], repairs)
    cases = trace_cases(documents, variants, spec, answers, reviewed, score)
    outputs = {
        "probe.json": probe.summary, "proposals.jsonl": proposals, "variants.jsonl": variants,
        "repairs.jsonl": repairs, "results.jsonl": reviewed["results"], "evidence.jsonl": reviewed["evidence"],
        "attribution.json": reviewed["summary"], "metrics.json": score, "cases.jsonl": cases,
        "report.md": render(score, cases, summary, probe.summary),
    }
    for name, value in outputs.items():
        _write(folder / name, value)
    names = [*outputs, *("inputs/" + name for name in inputs), *("trial/" + n for n in TRIAL_FILES)]
    stable = {name: manifest.file_hash(folder / name) for name in sorted(names)}
    receipt = {
        "protocol": "geo-synthetic-reproduction-v1", "mode": "synthetic", "split": "dev",
        "python_version": list(sys.version_info[:3]),
        "run_hash": spec.run_hash, "scope_hash": score["scope_hash"], "data_hash": score["data_hash"],
        "model_calls": summary["model_calls"], "actual_answer_count": summary["actual_answer_count"],
        "planned_n": score["planned_n"], "valid_n": score["valid_n"], "cost_cny": score["resources"]["cost_cny"],
        "code_sha256": {**spec.settings["code"], **code}, "files_sha256": stable,
        "volatile_sha256": {name: manifest.file_hash(folder / name) for name in VOLATILE},
    }
    receipt["reproduction_hash"] = canonical_hash({k: v for k, v in receipt.items() if k != "volatile_sha256"})
    _write(folder / "manifest.json", receipt)
    return receipt


def verify_packet(folder, spec, fresh):
    """Compare to an independently rebuilt packet. Only wall clocks and local timings can vary."""
    folder = Path(folder)
    saved = read_json(folder / "manifest.json")
    expected = read_json(fresh / "manifest.json")
    for name, digest in expected["files_sha256"].items():
        _require(manifest.file_hash(folder / name) == digest, f"reproduction mismatch: {name}")
    expected["volatile_sha256"] = {name: manifest.file_hash(folder / name) for name in VOLATILE}
    _require(canonical_hash(saved) == canonical_hash(expected), "manifest or journal fingerprint mismatch")
    rows, pending, tail = trial_store._recover(folder / "trial/journal.jsonl", spec)
    _require(pending is None and canonical_hash(rows) == canonical_hash(read_jsonl(fresh / "trial/answers.jsonl")),
             "journal response mismatch")
    fresh_summary = read_json(fresh / "trial/summary.json")
    _require(canonical_hash(read_json(folder / "trial/summary.json")) ==
             canonical_hash({**fresh_summary, "journal_tail": tail}),
             "journal summary mismatch")
    return saved
