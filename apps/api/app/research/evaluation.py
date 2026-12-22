"""Offline, descriptive scoring of one pre-registered A/B/D run (MVP-T08).

Consumes adjudicated labels, never infers support from similarity or a domain.
No application, database, model or network dependencies.
"""

import hashlib
import json
import math
import re
import unicodedata
from collections import Counter
from decimal import Decimal


VERSION = "geo-mvp-1"
ARMS = ("A", "B", "D")
FAILURES = ("failed", "cancelled", "unconfigured", "incomplete", "invalid")
SUPPORT = ("supported", "partial", "unsupported", "contradicted", "unknown")
PRIMARY = "supported_target_citation"
_CANDIDATE_FAILURES = ("refused", "failed", "cancelled", "incomplete", "blocked")
_BLOCK_REASONS = {
    "invalid_plain_text", "unknown_claim", "diagnosed_patch_mismatch", "unchanged_output",
    "edit_limit_exceeded", "unverified_number", "protected_fact_changed", "inverse_mismatch",
}
_SKIP_REASONS = {
    "missing_evidence", "site_unknown", "site_evidence_mismatch", "qualified_evidence_context",
    "possible_existing_claim", "unobserved_layer", "extraction_gap", "retrieval_gap", "context_gap",
    "already_supported", "unsupported_completion_strategy",
}


def canonical_hash(value):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _text(value):
    return isinstance(value, str) and value.strip() == value and bool(value)


def _digest(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def _flags(row, *keys):
    for key in keys:
        _require(type(row.get(key)) is bool, f"{key}: boolean required")


def _ids(values, field):
    _require(isinstance(values, list) and all(_text(v) for v in values), f"{field}: ID list required")
    _require(len(set(values)) == len(values), f"{field}: duplicate ID")
    return set(values)


def _index(rows, *fields):
    _require(isinstance(rows, list), "expected records")
    out = {}
    for row in rows:
        _require(isinstance(row, dict), "expected JSON object")
        ids = tuple(row.get(field) for field in fields)
        _require(all(_text(x) for x in ids), f"missing ID in {fields}")
        key = ids[0] if len(ids) == 1 else ids
        _require(key not in out, f"duplicate record for {fields}")
        out[key] = row
    return out


def _validate_plan(plan):
    _require(isinstance(plan, dict) and plan.get("mode") in ("synthetic", "controlled"), "invalid plan mode")
    _require(_text(plan.get("experiment_id")) and _digest(plan.get("config_hash")), "missing experiment/config")
    targets = _index(plan.get("targets"), "target_document_id")
    questions = _index(plan.get("questions"), "question_id")
    for target in targets.values():
        _flags(target, "should_repair", "internal_fault")
        _require(not (target["internal_fault"] and target["should_repair"]), "internal fault must be a negative control")
        versions = target.get("versions")
        _require(isinstance(versions, dict) and set(versions) == set(ARMS) and
                 all(_digest(h) for h in versions.values()), "invalid A/B/D versions")
        _require(_text(target.get("target_merchant_id")) and _digest(target.get("background_hash")), "invalid target")
    for question in questions.values():
        doc = question.get("target_document_id")
        _require(_text(doc) and doc in targets and
                 question.get("target_merchant_id") == targets[doc]["target_merchant_id"], "invalid question target")
        _flags(question, "natural_recommendation")
        _ids(question.get("fact_ids"), "fact_ids")
    _require(targets and {q["target_document_id"] for q in questions.values()} == set(targets), "uncovered targets")
    if plan["mode"] == "controlled":
        _require(all(_digest(plan.get(key)) for key in ("manifest_hash", "holdout_hash")), "missing run hashes")
        counts = Counter(q["target_merchant_id"] for q in questions.values())
        _require(6 <= len(targets) <= 10 and sorted(counts.values()) == [10, 10, 10], "controlled design mismatch")
        _require(all(q.get("split") == "holdout" for q in questions.values()), "holdout split required")
    return targets, questions


def _usage(row):
    usage = row.get("usage")
    _require(isinstance(usage, dict), "usage required, use null for unknown fields")
    for key in ("input_tokens", "output_tokens", "latency_ms", "cost_cny"):
        _require(key in usage, f"missing usage.{key}")
        val = usage[key]
        if val is not None:
            types = (int,) if key.endswith("_tokens") else (int, float)
            _require(type(val) in types and 0 <= val < math.inf, f"invalid usage.{key}")
    return usage


def _resources(rows):
    """Never pass a partial bill off as the total. Quantiles use nearest rank."""
    result = {"records": len(rows)}
    for key in ("input_tokens", "output_tokens", "cost_cny", "latency_ms"):
        known = sorted(row[key] for row in rows if row[key] is not None)
        result[key + "_missing"] = len(rows) - len(known)
        if key == "latency_ms":
            for p in (50, 95):
                result[f"p{p}_ms"] = known[math.ceil(p * len(known) / 100) - 1] if known else None
        else:
            total = float(sum(Decimal(str(v)) for v in known)) if key == "cost_cny" else sum(known)
            result[key + "_known"] = total if known else None
            result[key] = total if known and len(known) == len(rows) else None
    return result


def _retrieval(row, doc, version):
    """Check T03's canonical page ranks and retain only actual prompt IDs."""
    pages = row.get("pages")
    if pages is None:
        _require(row["status"] != "succeeded" and not row.get("context_map") and
                 row.get("target_rank") is None, "missing retrieval for usable answer")
        return None, set()
    _require(isinstance(pages, list), "expected deduplicated pages")
    ranked = _index(pages, "document_id")
    for rank, page in enumerate(pages, 1):
        _require(type(page.get("rank")) is int and page["rank"] == rank and
                 _digest(page.get("version_hash")), "invalid page rank/version")
    if doc in ranked:
        _require(ranked[doc]["version_hash"] == version, "stale target page")
    rank = ranked[doc]["rank"] if doc in ranked else 0
    if rank > 10:
        rank = 0
    if "target_rank" in row:
        _require(type(row["target_rank"]) in (int, type(None)) and row["target_rank"] == (rank or None),
                 "target rank mismatch")
    if row["status"] != "succeeded":
        return rank, set()
    context = _index(row.get("context_map"), "citation_id")
    actual = _ids(row.get("actual_context_ids"), "actual_context_ids")
    _require(actual <= context.keys(), "actual prompt ID absent from context map")
    for item in context.values():
        key = item.get("document_id")
        _require(_text(key) and key in ranked and item.get("version_hash") == ranked[key]["version_hash"],
                 "context page not ranked or wrong version")
    return rank, {key for key in actual if context[key]["document_id"] == doc}


def _judgements(row, target_ids, facts):
    _flags(row, "refused", "mentioned", "recommended")
    _require(not row["recommended"] or row["mentioned"], "positive recommendation without mention")
    adopted = _ids(row.get("adopted_fact_ids"), "adopted_fact_ids")
    _require(adopted <= facts, "fact outside registration")
    claims = _index(row.get("claims"), "claim_id")
    _require(not row["refused"] or not (claims or adopted or row["recommended"] or row["mentioned"]),
             "refusal must be an explicit zero, not an unlabeled response")
    cited = supported = unknown = False
    correct = judged = ungrounded_ids = 0
    stray = row.get("unattached_markers", [])
    _require(isinstance(stray, list), "invalid unattached marker list")
    marker_fields = {"start", "end", "citation_id", "reason"}
    if not row["refused"]:
        marker_fields.add("kind")
    for item in stray:
        _require(isinstance(item, dict) and set(item) == marker_fields
                 and (row["refused"] or item["kind"] == "unlinked")
                 and _text(item["reason"]) and _text(item["citation_id"])
                 and re.fullmatch(r"S[1-9][0-9]*", item["citation_id"])
                 and type(item["start"]) is int and item["start"] >= 0 and type(item["end"]) is int
                 and item["end"] == item["start"] + len(item["citation_id"]) + 2, "bad unattached marker")
        ungrounded_ids += item["citation_id"] not in row["actual_context_ids"]
    ordered = sorted(stray, key=lambda m: m["start"])
    _require(all(a["end"] <= b["start"] for a, b in zip(ordered, ordered[1:])), "overlapping unattached markers")
    for claim in claims.values():
        _flags(claim, "relevant")
        _require("correct" in claim and type(claim["correct"]) in (bool, type(None)), "bad correctness label")
        judged += claim["correct"] is not None
        correct += claim["correct"] is True
        citations = claim.get("citations")
        _require(isinstance(citations, dict), "missing explicit citations")
        for key, label in citations.items():
            _require(_text(key) and label in SUPPORT, "bad support label")
            ungrounded_ids += key not in row["actual_context_ids"]
            if key in target_ids:
                cited = True
                if claim["relevant"]:
                    supported |= label == "supported"
                    unknown |= label == "unknown"
    _require(not adopted or correct, "adopted fact without a correct claim")
    return {
        "target_citation": int(cited), PRIMARY: int(supported),
        "support_unknown": int(unknown and not supported),
        "mention": int(row["mentioned"]), "recommendation": int(row["recommended"]),
        "refusal": int(row["refused"]), "adopted": len(adopted),
        "correct": correct, "judged": judged, "unjudged": len(claims) - judged,
        "unmapped_citations": ungrounded_ids,
        **({"unattached_markers": len(stray)} if stray else {}),
    }


def _answer(row, question, target, scope_hash):
    arm = row["arm"]
    doc = target["target_document_id"]
    version = target["versions"][arm]
    _require(row.get("scope_hash") == scope_hash, "scope mismatch")
    _require(all(row.get(field) == target[field] for field in
                 ("target_document_id", "target_merchant_id", "background_hash")), "target/background mismatch")
    _require(row.get("target_version_hash") == version, "wrong arm version")
    status = row.get("status")
    _require(status in (*FAILURES, "succeeded"), "invalid status")
    rank, target_ids = _retrieval(row, doc, version)
    facts = set(question["fact_ids"])
    result = {"status": status, "target_rank": rank, "usage": _usage(row),
              "target_document_id": doc, "target_merchant_id": target["target_merchant_id"],
              "eligible": question["natural_recommendation"], "opportunities": len(facts)}
    if status == "succeeded":
        _require(not row.get("reason"), "success with failure reason")
        result.update(_judgements(row, target_ids, facts))
    else:
        _require(_text(row.get("reason")), "failure needs reason")
        result["reason"] = row["reason"]
    return result


def _normal(text):
    _require(isinstance(text, str), "visible text required")
    return " ".join(unicodedata.normalize("NFKC", text).split())


def _edit_ratio(before, after):
    """Levenshtein distance in normalized visible characters; trim common ends."""
    length = max(len(before), len(after))
    if not length:
        return None
    start = 0
    while start < min(len(before), len(after)) and before[start] == after[start]:
        start += 1
    end = 0
    while end < min(len(before), len(after)) - start and before[-end-1] == after[-end-1]:
        end += 1
    a = before[start:len(before)-end]
    b = after[start:len(after)-end]
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1] / length


def _repair(row, target):
    _flags(row, "wrong_entity", "wrong_action", "protected_damage", "effective")
    for key in ("changed_blocks", "schema_changes"):
        _require(type(row.get(key)) is int and row[key] >= 0, f"invalid {key}")
    action = row.get("action")
    _require(action in ("edit", "noop", "internal_fix", "collect", "abstain", "rejected"), "invalid repair action")
    before, after = _normal(row.get("before")), _normal(row.get("after"))
    for arm, value in (("A", before), (row["arm"], after)):
        _require(hashlib.sha256(value.encode()).hexdigest() == target["versions"][arm], "repair version drift")
    edited = action == "edit"
    _require(bool(row["changed_blocks"]) == (before != after) and
             edited == bool(before != after or row["schema_changes"]), "edit contradicts change record")
    claims = _index(row.get("claims"), "claim_id")
    _require(edited or not claims, "new claims without intervention")
    _require(all(c.get("support") in SUPPORT for c in claims.values()), "invalid patch claim support")
    unsupported = sum(c["support"] != "supported" for c in claims.values())
    should = target["should_repair"]
    wrong = edited and (not should or row["wrong_entity"] or row["wrong_action"] or row["protected_damage"]
                        or unsupported > 0)
    _require(not row["effective"] or (edited and not wrong), "invalid effective repair")
    return {
        "action": action, "edited": edited, "wrong": wrong, "should": should,
        "internal_fault": target["internal_fault"], "effective": row["effective"],
        "unsupported": unsupported, "claim_n": len(claims), "usage": _usage(row),
        "modification": _edit_ratio(before, after), "before_empty": not before,
        "changed_blocks": row["changed_blocks"], "schema_changes": row["schema_changes"],
    }


def _candidate(row):
    """Check T05 provenance fields. The custodian separately verifies the exact source ledger."""
    _require(row.get("synthetic") is False and _digest(row.get("candidate_id")),
             "non-synthetic candidate digest required")
    status, action, reason = row.get("candidate_status"), row["action"], row.get("reason")
    _require(_text(reason) and any(not c.isspace() and not unicodedata.category(c).startswith("C")
                                   for c in reason), "candidate reason required")
    _require(row["schema_changes"] == 0 and row["changed_blocks"] == int(action == "edit"),
             "candidate block mismatch")
    # Pending describes the generated candidate before human review. Its final
    # disposition is encoded by the action, including a human veto.
    if status == "pending_review":
        _require(action in ("edit", "rejected"), "candidate decision mismatch")
        code = "applied" if action == "edit" else "human_rejected"
    elif status == "skipped":
        _require(action == "abstain" or (row["arm"] == "D" and action in ("noop", "internal_fix", "collect")),
                 "skipped candidate action mismatch")
        code = reason if reason in _SKIP_REASONS else action
    else:
        _require(status in _CANDIDATE_FAILURES and action == "rejected", "invalid candidate failure")
        # Never project free-form model errors, responses or review notes into summaries.
        known = _BLOCK_REASONS if status == "blocked" else {"timeout", "engine_timeout", "engine_exit"}
        code = reason if reason in known else status
    return dict(candidate_id=row["candidate_id"], candidate_status=status, reason_code=code)


def _ratio(n, d):
    return n / d if d and n is not None else None


def _metric(name, num, den, planned, valid, reasons, hashes):
    return {
        **hashes, "metric_id": name, "scoring_version": VERSION,
        "numerator": num, "denominator": den, "estimate": _ratio(num, den),
        "planned_n": planned, "valid_n": valid, "coverage": _ratio(valid, planned),
        "missing_by_reason": dict(reasons),
    }


def _observations(answers):
    """Per-question numerators and denominators for matched comparisons."""
    measures = {key: {} for key in (
        "target_hit_at_5", "target_mrr_at_10", "target_citation", PRIMARY,
        "support_unknown", "mention", "recommendation", "refusal", "fact_adoption", "fact_accuracy",
    )}
    for q, row in answers.items():
        rank = row["target_rank"]
        if rank is not None:
            measures["target_hit_at_5"][q] = (int(1 <= rank <= 5), 1)
            measures["target_mrr_at_10"][q] = (1 / rank if rank else 0, 1)
        if row["status"] != "succeeded":
            continue
        for key in ("target_citation", PRIMARY, "support_unknown", "mention", "refusal"):
            measures[key][q] = (row[key], 1)
        if row["eligible"]:
            measures["recommendation"][q] = (row["recommendation"], 1)
        if row["opportunities"]:
            measures["fact_adoption"][q] = (row["adopted"], row["opportunities"])
        if row["judged"]:
            measures["fact_accuracy"][q] = (row["correct"], row["judged"])
    return measures


def _answer_metrics(answers, observations, hashes):
    metrics = {}
    for name, observed in observations.items():
        eligible = {qid: row for qid, row in answers.items()
                    if (name != "recommendation" or row["eligible"])
                    and (name != "fact_adoption" or row["opportunities"])}
        missing = Counter(row.get("reason", "no_judged_claims") for q, row in eligible.items() if q not in observed)
        num = sum(pair[0] for pair in observed.values())
        den = sum(pair[1] for pair in observed.values())
        if name == "fact_adoption":
            # All preregistered opportunities, even if a response failed. Do not
            # manufacture a zero effect for an entirely unobserved experiment.
            den = sum(row["opportunities"] for row in eligible.values())
            if not observed:
                num = None
        if not eligible:
            missing["not_applicable"] = len(answers)
        metrics[name] = _metric(name, num, den, len(eligible), len(observed), missing, hashes)
    main = metrics[PRIMARY]
    upper = _ratio(main["numerator"] + metrics["support_unknown"]["numerator"], main["denominator"])
    main.update({"lower": main["estimate"], "upper": upper})
    accuracy = metrics["fact_accuracy"]
    accuracy["unjudged_claims"] = sum(row.get("unjudged", 0) for row in answers.values())
    return metrics


def _repair_metrics(rows, original, hashes):
    count = len(rows)
    ratios = ([0 for row in rows if not row["before_empty"]] if original else
              [row["modification"] for row in rows if row["modification"] is not None])
    empty = {"empty_text_pair": count - len(ratios)} if count > len(ratios) else {}
    metrics = {"content_modification": _metric(
        "content_modification", sum(ratios), len(ratios), count, len(ratios), empty, hashes)}
    # A is never judged as a repair or charged an editing cost.
    if original:
        rows = []
    edits = [row for row in rows if row["edited"]]
    required = [row for row in rows if row["should"]]
    negatives = [row for row in rows if not row["should"]]
    controls = [row for row in rows if row["internal_fault"]]
    counts = (
        ("wrong_repair", sum(row["wrong"] for row in edits), len(edits)),
        ("missed_repair", sum(not row["effective"] for row in required), len(required)),
        ("unsupported_claim", sum(row["unsupported"] for row in edits), sum(row["claim_n"] for row in edits)),
        ("over_intervention", sum(row["edited"] for row in negatives), len(negatives)),
        ("internal_intervention", sum(row["edited"] for row in controls), len(controls)),
        ("abstention", sum(row["action"] == "abstain" for row in rows), len(rows)),
    )
    for name, n, d in counts:
        missing = {} if d else {"not_applicable": count}
        metrics[name] = _metric(name, n, d, d, d, missing, hashes)
    result = {
        "metrics": metrics, "actions": dict(Counter(row["action"] for row in rows)),
        "effective_n": sum(row["effective"] for row in edits),
        "ineffective_harmless_n": sum(not row["effective"] and not row["wrong"] for row in edits),
        "changed_blocks": sum(row["changed_blocks"] for row in rows),
        "schema_changes": sum(row["schema_changes"] for row in rows),
    }
    if rows and "candidate_status" in rows[0]:
        status = Counter(row["candidate_status"] for row in rows)
        reasons = Counter(row["reason_code"] for row in rows if row["candidate_status"] in _CANDIDATE_FAILURES)
        result["candidate_outcomes"] = dict(
            slots=count, applied=len(edits), not_applied=count - len(edits),
            human_rejected=status["pending_review"] - len(edits),
            status_counts=dict(status), failure_reasons=dict(reasons),
        )
    return result


def _pairs(left, right, eligible):
    common = sorted(left.keys() & right.keys())
    result = {"paired_n": len(common), "missing_d_only": len(right.keys() - left.keys()),
              "missing_baseline_only": len(left.keys() - right.keys()),
              "missing_both": eligible - len(left.keys() | right.keys())}
    for label, side in (("d", left), ("baseline", right)):
        n = sum(side[q][0] for q in common)
        d = sum(side[q][1] for q in common)
        result[label] = _ratio(n, d)
        result[label + "_denominator"] = d
    d, b = result["d"], result["baseline"]
    delta = d - b if common else None
    result["difference_pp"] = 100 * delta if common else None
    result["relative_percent"] = 100 * delta / b if b else None
    result["direction"] = None if delta is None else "up" if delta > 0 else "down" if delta < 0 else "flat"
    return result


def _group(merchant, qids, docs, answers, repairs, hashes):
    arms, observations = {}, {}
    for arm in ARMS:
        run = {q: answers[q, arm] for q in qids}
        edits = [repairs[doc, "B" if arm == "A" else arm] for doc in docs]
        observations[arm] = _observations(run)
        metrics = _answer_metrics(run, observations[arm], hashes)
        answer_usage = [row["usage"] for row in run.values()]
        edit_usage = [row["usage"] for row in edits] if arm != "A" else []
        success = [row for row in run.values() if row["status"] == "succeeded"]
        arms[arm] = {
            "planned_n": len(qids), "valid_n": len(success),
            "valid_document_n": len({row["target_document_id"] for row in success}),
            "valid_merchant_n": len({row["target_merchant_id"] for row in success}),
            "status_counts": dict(Counter(row["status"] for row in run.values())),
            "failures": dict(Counter(row["reason"] for row in run.values() if "reason" in row)),
            "unmapped_citations": sum(row["unmapped_citations"] for row in success),
            **({"unattached_markers": sum(row.get("unattached_markers", 0) for row in success)}
               if any("unattached_markers" in row for row in success) else {}),
            "metrics": metrics, "diagnostics": _repair_metrics(edits, arm == "A", hashes),
            "resources": {"answers": _resources(answer_usage), "edits": _resources(edit_usage),
                          "combined": _resources(answer_usage + edit_usage)},
        }
    pairs = {
        "D-" + base: {name: _pairs(obs, observations[base][name], arms["D"]["metrics"][name]["planned_n"])
                      for name, obs in observations["D"].items()}
        for base in ("B", "A")
    }
    return {"target_merchant_id": merchant, "target_document_count": len(docs), "arms": arms, "pairs": pairs}


def evaluate(plan, results, repairs):
    """Compute complete reports or reject an unaccounted or incomparable ledger."""
    targets, questions = _validate_plan(plan)
    ledger = _index(results, "question_id", "arm")
    proposals = _index(repairs, "target_document_id", "arm")
    _require(set(ledger) == {(q, a) for q in questions for a in ARMS}, "missing or unplanned answer cells")
    _require(set(proposals) == {(d, a) for d in targets for a in ("B", "D")}, "missing or unplanned edit cells")
    if plan["mode"] == "controlled":
        _index(repairs, "candidate_id")
    scope_hash = canonical_hash(plan)
    hashes = {"scope_hash": scope_hash, "data_hash": canonical_hash(
        [[table[key] for key in sorted(table)] for table in (ledger, proposals)])}
    answers = {}
    for q, arm in sorted(ledger):
        question = questions[q]
        target = targets[question["target_document_id"]]
        try:
            row = ledger[q, arm]
            if plan["mode"] == "controlled":
                _require(row.get("synthetic") is False and row.get("split") == "holdout",
                         "only non-synthetic holdout cells allowed")
            answers[q, arm] = _answer(ledger[q, arm], question, target, scope_hash)
        except ValueError as exc:
            raise ValueError(f"{q}/{arm}: {exc}") from exc
    edits = {}
    for doc, arm in sorted(proposals):
        try:
            edits[doc, arm] = _repair(proposals[doc, arm], targets[doc])
            if plan["mode"] == "controlled":
                edits[doc, arm].update(_candidate(proposals[doc, arm]))
        except ValueError as exc:
            raise ValueError(f"{doc}/{arm}: {exc}") from exc
    groups = []
    for merchant in [None, *sorted({t["target_merchant_id"] for t in targets.values()})]:
        qids = sorted(q for q, item in questions.items() if not merchant or item["target_merchant_id"] == merchant)
        docs = sorted({questions[q]["target_document_id"] for q in qids})
        groups.append(_group(merchant, qids, docs, answers, edits, hashes))
    return {
        **hashes, "scoring_version": VERSION, "mode": plan["mode"], "experiment_id": plan["experiment_id"],
        "primary": PRIMARY, "primary_comparison": "D-B", "planned_n": len(ledger),
        "valid_n": sum(row["status"] == "succeeded" for row in answers.values()),
        "resources": _resources([row["usage"] for row in (*answers.values(), *edits.values())]),
        "groups": groups,
        "cases": [{"question_id": q, "arm": arm, **row} for (q, arm), row in answers.items()],
        "repair_cases": [{"target_document_id": doc, "arm": arm, **row} for (doc, arm), row in edits.items()],
    }
