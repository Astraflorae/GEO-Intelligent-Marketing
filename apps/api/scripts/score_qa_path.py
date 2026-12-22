"""Recheck the frozen two-version QA path, including each request and blinded review mapping."""
import argparse
from collections import Counter
from datetime import datetime
import json
import math
from pathlib import Path
from random import SystemRandom
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import run_qa_path as run, score_qa_transfer as common

ROOT = run.HERE
VERSIONS = {"before": run.OLD, "after": "760b907a991127fabe22ad698bc1784a8aae3471"}
require, digest, read = common.require, common.digest, common.read
JUDGES = ("A", "B")


def _valid_time(value):
    return type(value) in (float, int) and math.isfinite(value) and value >= 0


def _check_scope(scope, owner, items, sources):
    keys = scope["keys"]
    lines = scope["text"].splitlines()
    require(len(keys) == len(lines) == len(set(keys)) and set(keys) <= sources, "unlisted evidence")
    for key, line in zip(keys, lines, strict=True):
        parts = line.split(" · ")
        require(key[0] == owner and len(parts) == 3 and parts[0] == "条目 "+run.uid("item-"+key)
                and parts[2] == items[key]["text"], "prompt line does not match item")


def _check_calls(row, q, views):
    calls, final = row["requests"], row["final_input"]
    if not calls:
        require(final is None and row["status"] != "failed", "missing call history")
        return
    require(row["provider"] == "local_cpu" and views, "unknown generation path")
    raw = ""
    for i, call in enumerate(calls):
        idx, messages = call["scope"], call["messages"]
        require(type(idx) is int and 0 <= idx < len(views) and _valid_time(call["elapsed_ms"]), "bad call")
        if i:
            prev = calls[i-1]
            require(prev.get("finish") == "length", "unexpected retry")
            if idx == prev["scope"]:
                require([m["role"] for m in messages] == ["system", "user", "assistant", "user"]
                        and messages[:2] == prev["messages"][:2], "bad continuation")
            else:
                require(idx == prev["scope"]+1 and len(messages) == 2
                        and views[idx]["keys"] == views[idx-1]["keys"][:max(3, len(views[idx-1]["keys"])//2)],
                        "wrong retry scope")
                raw = ""
        else:
            require(idx == 0 and len(messages) == 2, "bad initial call")
        require([m["role"] for m in messages[:2]] == ["system", "user"]
                and messages[1]["content"] == "问题："+q+"\n\n资料：\n"+views[idx]["text"],
                "wrong question or visible evidence")
        if "failure" in call:
            require(i == len(calls)-1 and row["status"] == "failed", "unrecorded failure")
            continue
        require(call["response_model"] == run.base.SETTINGS["model"] and call["finish"] in ("stop", "length")
                and isinstance(call["raw"], str), "wrong response")
        raw += call["raw"]
        usage = call.get("usage")
        if usage is not None:
            p, c, t = (usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
            require(all(type(x) is int for x in (p, c, t)) and p > 0 and 0 <= c <= run.base.SETTINGS["max_tokens"]
                    and p+c == t, "wrong usage")
    require(calls[-1]["scope"] == len(views)-1, "missing last prompt")
    if row["status"] == "failed":
        require(final is None and not row["cited"], "failed answer was scored")
    else:
        require(final is not None and final["keys"] == views[-1]["keys"] and final["raw"] == raw,
                "wrong final evidence or output")


def validate(row, previous, group, qid, questions, items):
    owner, question = questions[qid]
    require(row["previous"] == previous and digest({k: v for k,v in row.items() if k != "sha256"}) == row["sha256"],
            "broken ledger")
    require(row["stage"] == group and row["question"] == question and row["question_id"] == qid
            and _valid_time(row["elapsed_ms"]) and datetime.fromisoformat(row["finished_at"]).tzinfo is not None,
            "changed question or metadata")
    require(row["status"] in ("completed","no_knowledge","failed") and isinstance(row["content"], str)
            and row["trust"] in ("grounded", "unverified", "not_applicable"), "wrong outcome")
    sources = set(row["sources"])
    cited = set(row["cited"])
    require(all(k in items and k[0] == owner for k in sources.union(row["retrieved"]))
            and sorted(sources) == row["sources"] and sorted(cited) == row["cited"] and cited <= sources,
            "foreign or duplicate evidence")
    views = row["views"]
    for scope in views:
        _check_scope(scope, owner, items, sources)
    _check_calls(row, question, views)
    if row["requests"] or row["provider"] == "local_evidence":
        require(views and cited <= set(views[-1]["keys"]), "citation outside final scope")
    if row["provider"] == "local_evidence":
        require(row["timings"]["rule_evidence_hits"] == len(cited) and not row["requests"]
                and all(items[k]["text"] in row["content"] for k in cited)
                and (row["trust"] != "grounded" or cited), "untraceable rule answer")
    elif not row["requests"]:
        require(not cited and row["trust"] != "grounded", "unexpected non-model claim")
    saved = {k: row[k] for k in (*run.FIELDS, "sources", "cited")}
    require(row["reloaded"] == digest(saved), "reload mismatch")
    return row["sha256"]


def load(folder, rev, group):
    plan = read(folder / "plan.json")
    require(plan == run.meta(rev,group), "changed plan")
    _, items, questions, _ = run.corpus(group)
    rows, previous = {}, digest(plan)
    lines = (folder/"answers.jsonl").read_bytes().splitlines()
    require(len(lines) == len(questions), "incomplete batch")
    for qid,line in zip(questions,lines,strict=True):
        row = json.loads(line, object_pairs_hook=common.legacy.unique)
        previous = validate(row, previous, group, qid, questions, items)
        rows[qid] = row
    return rows


def observed(group, root=ROOT/"observed"):
    return {version:load(root/group/version, rev, group) for version,rev in VERSIONS.items()}


def _declarations(row):
    """Parser declarations and application backfills are different evidence."""
    if not row["final_input"]:
        return set(), 0
    scope = {run.uid("item-"+k):k for k in row["final_input"]["keys"]}
    declared = row["final_input"]["declared"]
    if not isinstance(declared,list):
        return set(), 1
    valid = [scope[d] for d in declared if isinstance(d,str) and d in scope]
    return set(valid), len(declared)-len(valid)


def arm(rows, pairs):
    metrics = Counter()
    incomplete = {}
    complete = set()
    calls = [call for row in rows.values() for call in row["requests"]]
    for q, row in rows.items():
        pid = q.split("-")[0]
        need = set(pairs[pid]["requires"])
        cited = set(row["cited"])
        final = set(row["views"][-1]["keys"]) if row["views"] else set()
        model = bool(row["requests"])
        declared, invalid = _declarations(row)
        metrics["model_questions"] += model
        metrics["failed"] += row["status"] == "failed"
        metrics["rule_questions"] += row["provider"] == "local_evidence"
        metrics["unlinked_raw_ids_or_tokens"] += invalid
        metrics["model_declared_links"] += len(cited & declared)
        metrics["auto_links"] += len(cited - declared) if model else 0
        metrics["rule_links"] += len(cited) if row["provider"] == "local_evidence" else 0
        metrics["extra"] += len(cited-need)
        if not need:
            metrics["unknown"] += 1
            metrics["unknown_cited"] += bool(cited)
            continue
        metrics["required"] += len(need)
        metrics["required_cited"] += len(need & cited)
        metrics["answerable"] += 1
        metrics["initial_complete"] += need <= set(row["retrieved"])
        metrics["display_complete"] += need <= set(row["sources"])
        metrics["visible_complete"] += need <= final
        metrics["model_answerable"] += model
        metrics["model_visible_complete"] += model and need <= final
        if row["status"] == "failed":
            incomplete[q] = "failure"
        elif not need <= set(row["sources"]):
            incomplete[q] = "display_missing"
        elif not need <= final:
            incomplete[q] = "scope_missing"
        elif not need <= cited:
            incomplete[q] = "model_incomplete" if model else "rule_incomplete"
        else:
            metrics["complete_unverified"] += row["trust"] != "grounded"
            complete.add(q)
    complete_pairs = []
    for p in pairs:
        if pairs[p]["requires"] and all(p+"-"+s in complete for s in common.STYLES):
            complete_pairs.append(p)
    missing = sum(c.get("usage") is None for c in calls)
    metrics.update(dict(calls=len(calls), missing_usage=missing, truncated=sum(c.get("finish")=="length" for c in calls),
                        questions=len(rows), complete=len(complete), both=len(complete_pairs),
                        intents=sum(bool(spec["requires"]) for spec in pairs.values())))
    return dict(metrics, input_tokens=None if missing else sum(c["usage"]["prompt_tokens"] for c in calls),
                output_tokens=None if missing else sum(c["usage"]["completion_tokens"] for c in calls),
                elapsed_ms=round(sum(r["elapsed_ms"] for r in rows.values()), 2),
                reasons=dict(Counter(incomplete.values())), incomplete=incomplete,
                complete_ids=sorted(complete), both_ids=sorted(complete_pairs))


def comparison(stages, pairs, keys):
    selected = {p:v for p,v in pairs.items() if p[0] in keys}
    arms = {s:arm({k:r for k,r in rows.items() if k[0] in keys}, selected) for s,rows in stages.items()}
    changes = {}
    for m in ("complete_ids","both_ids"):
        a,b = (set(arms[v][m]) for v in VERSIONS)
        changes[m] = dict(gains=sorted(b-a), losses=sorted(a-b), retained=sorted(a&b))
    return dict(**arms, **changes, changed_text=[q for q,r in stages["before"].items()
                                                if q[0] in keys and r["content"] != stages["after"][q]["content"]])


def cards(stages, order):
    merchants, items, questions, _ = run.corpus("new")
    grouped = common.distinct({s+"/"+q:r for s,rows in stages.items() for q,r in rows.items()})
    require(len(order) == len(grouped) and set(order) == set(grouped), "incorrect review coverage")
    batch = []
    for i,key in enumerate(order,1):
        stage,qid = grouped[key][0].split("/")
        owner, question = questions[qid]
        batch.append(dict(card=f"R{i:03d}", merchant=merchants[owner][0],
                          facts=[v["text"] for k,v in items.items() if k[0] == owner],
                          question=question, reply=stages[stage][qid]["content"]))
    return batch, grouped


def write_json(path, data):
    with path.open("x", encoding="utf8", newline="\n") as out:
        out.write(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n")


def prepare(folder):
    stages = observed("new")
    order = list(common.distinct({s+"/"+q:r for s,rows in stages.items() for q,r in rows.items()}))
    folder.mkdir(exist_ok=False)
    mapping = {}
    for name in JUDGES:
        SystemRandom().shuffle(order)
        mapping[name] = order[:]
        batch,_ = cards(stages, order)
        write_json(folder/(name+".json"),batch)
    write_json(folder/"order.json",mapping)


def review(stages, folder):
    mapping = read(folder/"order.json")
    require(set(mapping) == set(JUDGES) and mapping["A"] != mapping["B"], "wrong judge set")
    labels = {}
    for name,order in mapping.items():
        rows,groups = cards(stages, order)
        record = read(folder/("review_"+name+".json"))
        marks = record["ratings"]
        require(record["cards"] == digest(rows) and record["judge"] == name and record["source"] == "ai_development"
                and set(marks) == {r["card"] for r in rows}, "changed review")
        labels[name] = {}
        for card,key in zip(rows,order,strict=True):
            mark = marks[card["card"]]
            require(mark["label"] in common.legacy.CLASSES and mark["reason"].strip(), "invalid review")
            for sample in groups[key]:
                labels[name][sample] = mark["label"]
    return labels


def summarize():
    result = {"mode":"synthetic_development","formal_answer_count":0}
    for group,food,retail in (("known","abef","xycd"), ("new","gh","ij")):
        stages = observed(group)
        pairs = run.corpus(group)[-1]
        result[group] = study = {"terminal": {s:list(rows.values())[-1]["sha256"] for s,rows in stages.items()}}
        if group == "known":
            stricter = dict(pairs, f1=dict(pairs["f1"], requires=["f01","f02"]))
            study["weekday_check"] = comparison(stages,stricter,food+retail)
        else:
            ratings = review(stages,ROOT)
            study["reviews"] = {k:digest(read(ROOT/("review_"+k+".json"))) for k in JUDGES}
            study["disagreements"] = sorted(k for k,v in ratings["A"].items() if ratings["B"][k] != v)
            study["cards_n"] = len(common.distinct({s+"/"+q:r for s,rows in stages.items() for q,r in rows.items()}))
        for name,keys in (("all",food+retail), ("dining",food), ("devices",retail),
                          *((k,k) for k in food+retail)):
            stats = study[name] = comparison(stages,pairs,keys)
            if group == "new":
                for version in VERSIONS:
                    stats[version]["judgments"] = {
                        judge:{kind:dict(Counter(labels[version+"/"+q] for q in stages[version] if q[0] in keys
                                              and bool(pairs[q.split("-")[0]]["requires"]) == yes))
                        for kind,yes in (("answerable",True),("unknown",False))}
                        for judge,labels in ratings.items()}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    opts = parser.add_mutually_exclusive_group(required=True)
    opts.add_argument("--verify", action="store_true")
    opts.add_argument("--write", type=Path)
    opts.add_argument("--cards", type=Path)
    args = parser.parse_args()
    if args.cards:
        prepare(args.cards)
    else:
        result = summarize()
        if args.write:
            write_json(args.write,result)
        else:
            require(digest(result) == digest(read(ROOT/"summary.json")), "recalculation mismatch")
        print(json.dumps({"digest":digest(result),"formal_answer_count":0,
                          "both":{g:[result[g]["all"][s]["both"] for s in VERSIONS] for g in run.GROUPS}}))
