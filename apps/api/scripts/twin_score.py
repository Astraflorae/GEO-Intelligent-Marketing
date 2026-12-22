"""Rebuild the sealed interventions without any retrieval, network or inference."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from itertools import combinations
import json
import math
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.research import twin_reply
from app.research.evaluation_io import read_json, read_jsonl
from scripts import benchmark_diagnosis, twin_run as trial
from scripts.twin_run import BASE, digest, require, METHODS, RULES, SCENES, SEARCH

OBS = BASE / "observed"
PLAN = "d519a6418b906feb021f869a074429e6ed18f1a3ee82c864535b75a25afe2299"
KEY = "8d31da86f10f6ef67b16113bebe442a40e2106c37bd4ef5971d5d818f5bb6315"
TERMINAL = "67613673fcedaafea9b820281284bd9e36257eb6272cc17f29797697a89b6d2c"
INTERNAL = {"crawl_gap", "extract_gap", "retrieve_gap"}
SIX = ("correct", "contradiction", "scope", "unsupported", "partial", "unclear")
READERS = "2859e8e29dc2864d3aa95492c56a699329e6e2df40060168d7c2bcc71fe87df5"


def latency(x):
    require(type(x) in (float, int) and math.isfinite(x) and x >= 0, "invalid elapsed time")
    return x


def decode(tasks, rows, plan_hash, terminal):
    require(len(rows) == len(tasks), "incomplete response ledger")
    prev, outputs, seen = plan_hash, {}, set()
    for n, (task, row) in enumerate(zip(tasks, rows, strict=True), 1):
        header = {k: v for k, v in task.items() if k != "messages"}
        header.update(index=n, prev=prev)
        require(set(row) == set(header) | {"started_at", "response", "elapsed_ms", "error", "sha256"}
                and digest(header) == digest({k: row[k] for k in header}), "wrong request identity")
        prev = digest({k: v for k, v in row.items() if k != "sha256"})
        require(prev == row["sha256"] and datetime.fromisoformat(row["started_at"]).utcoffset() == timedelta(0),
                "response digest or time")
        parsed, reason, usage = twin_reply.parse(row["response"], row["error"])
        require(reason not in ("身份异常", "记录异常"), "invalid server, model, or record")
        if row["response"] is not None:
            rid = row["response"]["id"]
            require(rid not in seen, "duplicate completion")
            seen.add(rid)
        if usage:
            require(usage["completion_tokens"] <= trial.OPTIONS["max_tokens"], "impossible completion length")
        pair = (task["qid"], task["method"])
        require(pair not in outputs, "duplicate condition")
        outputs[pair] = dict(answer=parsed, error=reason, usage=usage, ms=latency(row["elapsed_ms"]),
                             ids=task["ids"], prompt=task["prompt_hash"], index=n)
    require(prev == terminal, "terminal drift")
    return outputs


def prediction(item, docs, truth):
    """Label-free choice parsing first. Separately measure choice quality against the injected condition."""
    answer, ids = item["answer"], item["ids"]
    selected, invalid, fact, pred = [], 0, "", None
    if answer:
        pred, fact = trial.LABELS[answer["decision"]], answer["fact"].strip()
        for layer in ("site", "kb"):
            ref = answer[layer]
            if ref == 0:
                continue
            if 1 <= ref <= len(ids) and docs[ids[ref - 1]]["layer"] == layer:
                selected.append(ids[ref - 1])
            else:
                invalid += 1
    exact = [k for k in selected if docs[k]["text"].strip() == fact]
    kb_id = truth["support"].get("kb")
    return dict(predicted=pred, raw=answer["decision"] if answer else None,
                proposes=pred == "missing_site", grounded_edit=kb_id in exact,
                selected=selected, invalid_refs=invalid, fact=fact, located=bool(exact),
                quote_ok=bool(set(exact) & set(truth["support"].values())) if truth["support"] else not fact,
                retrieved=ids, prompt=item["prompt"], index=item["index"], error=item["error"],
                ms=item["ms"], tokens=item["usage"]["total_tokens"] if item["usage"] else None, usage=item["usage"])


def rule_prediction(row, truth):
    selected = [x["id"] for x in row["selected"] if x["sufficient"]]
    proposal = [x for x in row["actions"] if x["type"] == "publish_on_site"]
    kb_id = truth["support"].get("kb")
    return dict(predicted="insufficient" if row["verdict"] == "theme_only" else row["verdict"], raw=row["verdict"],
                proposes=bool(proposal), grounded_edit=bool(proposal and kb_id in selected and kb_id in proposal[0]["evidence"]),
                selected=selected, invalid_refs=0, fact="", located=None, quote_ok=None, retrieved=row["retrieved"],
                actions=row["actions"], channel=row["channel"], error=None, ms=latency(row["elapsed_ms"]), tokens=None)


def score(row, truth):
    target, expected = truth["expected"], set(truth["support"].values())
    selected = set(row["selected"])
    correct = not row["error"] and row["predicted"] == target
    strict = correct and selected == expected and row["invalid_refs"] == 0 and row["quote_ok"] is not False
    return dict(row, expected=target, correct=correct, strict=strict, accepted=len(expected & selected),
                extra=len(selected - expected), required=len(expected), case=truth["case"], sector=truth["sector"],
                wrong_edit=row["proposes"] and (target != "missing_site" or not row["grounded_edit"]))


def profiles(rows, generated):
    n = len(rows)
    valid = [r for r in rows if not r["error"]]
    needs = [r for r in valid if r["expected"] == "missing_site"]
    total = dict(n=n, valid=len(valid), failures=dict(Counter(r["error"] for r in rows if r["error"])),
                 correct=sum(r["correct"] for r in rows), strict=sum(r["strict"] for r in rows),
                 proposals=sum(r["proposes"] for r in rows), wrong_edits=sum(r["wrong_edit"] for r in rows),
                 internal_edits=sum(r["proposes"] and r["expected"] in INTERNAL for r in rows),
                 internal=sum(r["expected"] in INTERNAL for r in rows),
                 missed=sum(not r["proposes"] for r in needs), needed_valid=len(needs),
                 supported_edits=sum(r["grounded_edit"] and r["proposes"] for r in needs),
                 median_ms=round(median(r["ms"] for r in rows), 4),
                 total_tokens=None, **{k: sum(r[k] for r in rows) for k in ("accepted", "extra", "required", "invalid_refs")})
    if generated:
        used = [r["usage"] for r in rows if r["usage"]]
        total.update(missing_usage=n-len(used), nonempty=sum(bool(r["fact"]) for r in rows),
                     located=sum(r["located"] for r in rows), bad_refs=sum(r["invalid_refs"] > 0 for r in rows),
                     **{k: sum(r[k] for r in used) if used else None for k in
                        ("prompt_tokens", "completion_tokens", "total_tokens")})
    return total


def paired(rows):
    by_case = defaultdict(dict)
    for r in rows:
        by_case[r["case"]][r["expected"]] = r
    require(len(by_case) == 8 and all(set(v) == SCENES.keys() for v in by_case.values()), "missing twin")
    pairs = {}
    for a, b in combinations(SCENES, 2):
        groups = [(v[a], v[b]) for v in by_case.values()]
        pairs[f"{a}/{b}"] = dict(both=sum(x["correct"] and y["correct"] for x, y in groups),
                                  valid=sum(not x["error"] and not y["error"] for x, y in groups),
                                  same_input=sum("prompt" in x and x["prompt"] == y["prompt"] for x, y in groups))
    return dict(both_correct=pairs, all_six=sum(all(r["correct"] for r in group.values()) for group in by_case.values()))


def collisions(rows):
    """Exploratory best possible count for a deterministic function of these exact messages only."""
    groups = defaultdict(list)
    for r in rows:
        groups[r["prompt"]].append(r)
    return dict(distinct=len(groups), collisions=sum(len({r["expected"] for r in group}) > 1 for group in groups.values()),
                best_constant_per_prompt=sum(max(Counter(r["expected"] for r in group).values()) for group in groups.values()),
                different_decisions=sum(len({r["predicted"] for r in group if not r["error"]}) > 1
                                        for group in groups.values()))


def summarize(rows, generated):
    result = profiles(rows, generated)
    result.update(paired(rows))
    for field in ("expected", "sector", "case"):
        result["by_" + field] = {label: profiles([r for r in rows if r[field] == label], generated)
                                for label in sorted({r[field] for r in rows})}
    result["matrix"] = {scene: dict(Counter(r["predicted"] or "failure" for r in rows if r["expected"] == scene))
                        for scene in SCENES}
    if generated:
        result["prompt_groups"] = collisions(rows)
    return result


def search_profile(data, key, rows):
    visible = set(data["index_snapshot"]) | {r["id"] for r in data["site"]}
    stats = Counter()
    for row in rows:
        expected = set(key[row["id"]]["support"].values())
        hits = row["hits"]
        require(len(hits) == len(row["scores"]) and all(math.isfinite(s) for s in row["scores"]), "scores")
        stats.update(indexed=len(expected & visible), all_required=len(expected), observed=len(expected & set(hits)),
                     questions=int(bool(expected & visible)), returned=len(hits),
                     first=int(bool(hits) and hits[0] in expected), any=int(bool(expected & set(hits))))
    return dict(stats, median_ms=round(median(latency(r["elapsed_ms"]) for r in rows), 4),
                channels=dict(Counter(r["route"] for r in rows)))


def assemble(data, key, traces, outputs):
    require(digest(key) == KEY and digest(data) == traces["meta"]["inputs_hash"], "supply drift")
    docs = trial.documents(data)
    gold = {qid: dict(verdict=t["expected"], support=list(t["support"].values())) for qid, t in key.items()}
    legacy = benchmark_diagnosis.summarize(data, gold, traces["rules"])
    methods = {m: [] for m in RULES + METHODS}
    groups = {c["id"]: {**{k: c[k] for k in ("id", "merchant", "sector", "question", "check")}, "scenes": []}
              for c in trial.cases()}
    for i, query in enumerate(data["questions"]):
        qid = query["id"]
        truth = key[qid]
        documents = [dict(id=k, layer=d["layer"], text=d["text"], indexed=d["layer"] == "site" or k in data["index_snapshot"],
                          required=k in truth["support"].values())
                     for k, d in docs.items() if k[0] == query["merchant"]]
        results = {}
        for method, rows in methods.items():
            if method in RULES:
                result = rule_prediction(traces["rules"][method][i], truth)
            else:
                result = prediction(outputs[qid, method], docs, truth)
            results[method] = score(result, truth)
            rows.append(results[method])
        groups[truth["case"]]["scenes"].append(dict(qid=qid, scene=truth["expected"], documents=documents, results=results))
    for group in groups.values():
        group["scenes"].sort(key=lambda s: list(SCENES).index(s["scene"]))
    summaries = {m: summarize(rows, m in METHODS) for m, rows in methods.items()}
    for m in RULES:
        for a, b in (("correct", "diagnosis_accuracy"), ("wrong_edits", "wrong_site_proposals"),
                     ("internal_edits", "internal_intervention"), ("accepted", "evidence_coverage")):
            require(summaries[m][a] == legacy[m][b]["n"], "inconsistent diagnosis counters")
    return dict(protocol=trial.VERSION, plan=PLAN, terminal=TERMINAL, formal_answers=0, human_reviews=0,
                source="synthetic_development", search={m: search_profile(data, key, traces["search"][m]) for m in SEARCH},
                cases=list(groups.values()), methods=summaries)


def rebuild():
    data, key, traces, tasks = trial.locked(OBS, PLAN)
    outputs = decode(tasks, read_jsonl(OBS / "answers.jsonl"), PLAN, TERMINAL)
    return assemble(data, key, traces, outputs)


def statements(report):
    """One judgment per case and distinct nonempty returned text, independent of method and scene."""
    tasks, positions = {}, {}
    catalog = {c["id"]: c for c in trial.cases()}
    for case in report["cases"]:
        ref = catalog[case["id"]]
        for scene in case["scenes"]:
            for method in METHODS:
                r = scene["results"][method]
                if not r["fact"]:
                    continue
                task = dict(question=ref["question"], fact=r["fact"], reference=ref["check"],
                            original=[ref[k] for k in ("site", "kb", "foil_site", "foil_kb",
                                                      "unrelated_site", "unrelated_kb")])
                code = digest([trial.VERSION, case["id"], task])[:12]
                require(tasks.setdefault(code, task) == task, "statement collision")
                positions[r["index"]] = code
    return dict(sorted(tasks.items())), positions


def grade(report, packets):
    tasks, positions = statements(report)
    require(len(packets) == 2, "two AI development readings required")
    for role, packet in zip("ab", packets, strict=True):
        require(set(packet) == {"role", "origin", "tasks_hash", "labels"} and packet["role"] == role
                and packet["origin"] == "ai_development_only" and packet["tasks_hash"] == digest(tasks)
                and set(packet["labels"]) == set(tasks)
                and all(v in SIX for v in packet["labels"].values()), "invalid development reading")
    labels = {}
    for key in tasks:
        a, b = (p["labels"][key] for p in packets)
        labels[key] = a if a == b else "disputed"
    counts = {m: Counter() for m in METHODS}
    for c in report["cases"]:
        for s in c["scenes"]:
            for m in METHODS:
                r = s["results"][m]
                key = positions.get(r["index"])
                label = labels[key] if key else ("failed" if r["error"] else "empty")
                r.update(fact_code=key, fact_label=label)
                counts[m][label] += 1
                if label == "correct" and not r["quote_ok"]:
                    counts[m]["correct_without_exact_support"] += 1
    report["readings"] = dict(tasks_hash=digest(tasks), readers_hash=digest(packets),
                              unique=len(tasks), nonempty=len(positions),
                              disagreements=[k for k, label in labels.items() if label == "disputed"],
                              methods={m: {k: counts[m][k] for k in (*SIX, "disputed", "failed", "empty",
                                                                      "correct_without_exact_support")} for m in METHODS})
    return report


def recheck():
    """Separate post-hoc rule replay. No expansion of the original model or test denominators."""
    data, key, original, tasks = trial.locked(OBS, PLAN)
    post = read_json(OBS / "recheck.json")
    require(digest(post) == "7f15c50d168ed499b1f34d090fc03e67a381ae3efb211914da780cc093ce423c"
            and post["meta"]["inputs_hash"] == digest(data) and trial.plan(data, post) == tasks,
            "post-hoc inventory or model input drift")
    old, new = (t["meta"]["sources"] for t in (original, post))
    require(set(old) == set(new) and {k for k in old if old[k] != new[k]} == {
        "app/degeo/product_scope.py", "app/degeo/evidence.py", "app/degeo/requirements.py"
    }, "unexpected module changed")
    gold = {qid: dict(verdict=t["expected"], support=list(t["support"].values())) for qid, t in key.items()}
    benchmark_diagnosis.summarize(data, gold, post["rules"])
    rows = {qid: {} for qid in key}
    for method in RULES:
        for first, second in zip(original["rules"][method], post["rules"][method], strict=True):
            require(first["retrieved"] == second["retrieved"] and first["channel"] == second["channel"],
                    "changed rule retrieval")
            qid = second["id"]
            rows[qid][method] = score(rule_prediction(second, key[qid]), key[qid])
    return dict(methods={m: summarize([v[m] for v in rows.values()], False) for m in RULES},
                rows=rows, posthoc=True, new_model_calls=0, trace_hash=digest(post))


def replay():
    report = rebuild()
    report["recheck"] = recheck()
    packets = [read_json(OBS / ("reader-" + role + ".json")) for role in "ab"]
    require(digest(packets) == READERS, "changed development readings")
    return grade(report, packets)


def export(report, folder):
    from app.research.twin_view import render
    html = render(report)
    folder.mkdir(exist_ok=False, parents=True)
    trial.save(folder / "report.json", report)
    with (folder / "见引-同题故障对照.html").open("xb") as f:
        f.write(html.encode("utf8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="new output directory")
    args = parser.parse_args()
    report = replay()
    if args.out:
        export(report, args.out)
    print(json.dumps(dict(verified=True, report_hash=digest(report), plan=PLAN, terminal=TERMINAL,
                          formal_answers=0, human_reviews=0,
                          correct={k: r["correct"] for k, r in report["methods"].items()},
                          readings=report["readings"]["unique"]), ensure_ascii=False, indent=2))
