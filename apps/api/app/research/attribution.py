"""T07: validate captured prompts and independent span labels before T08.

The parser locates explicit markers, never judges meaning. The evaluator owns
the audit log and the plan. Only the anonymous tasks go to the two reviewers.
"""

import re
import unicodedata
from collections import Counter
from datetime import UTC, datetime
from urllib.parse import urlsplit

from . import evaluation as ev
from .evaluation import _index, _require, _text, canonical_hash


VERSION = "geo-attribution-1"
MARKER = re.compile(r"\[(S[1-9][0-9]*)\]")
ATTACHED = re.compile(r"(?:[\s。、，,.;；！!?？]|\[S[1-9][0-9]*\])*")


def markers(answer):
    return [{"citation_id": m[1], "start": m.start(), "end": m.end()} for m in MARKER.finditer(answer)]


def _reason(value):
    return (_text(value) and all(c in "\n\t" or not unicodedata.category(c).startswith("C") for c in value)
            and any(unicodedata.category(c)[0] in "LNSP" for c in value))


def _reviewer_key(value):
    _require(_reason(value) and "\n" not in value and "\t" not in value, "invalid reviewer ID")
    return unicodedata.normalize("NFKC", value).casefold()


def _verify_context(trace, ctx, actual):
    """Compare prompt excerpts with the T03 ledger, including truncation."""
    q = ctx.get("question")
    sources = ctx.get("sources")
    proposed = _index(sources, "citation_id")
    mapping = _index(trace.get("context_map"), "citation_id")
    sent = _index(actual, "citation_id")
    _require(_text(q) and trace.get("context_hash") == canonical_hash([q, sources]), "context hash mismatch")
    _require(list(mapping) == list(proposed) and sent.keys() <= proposed.keys(), "source map mismatch")
    _require(trace.get("input_hash") == canonical_hash(
        [{"question_id": trace["question_id"], "text": q}, trace.get("index_hash")]), "query/index mismatch")
    for rank, (key, item) in enumerate(mapping.items(), 1):
        pages = trace.get("pages")
        _require(isinstance(pages, list) and len(pages) >= rank and isinstance(pages[rank-1], dict)
                 and key == f"S{rank}" and all(item.get(k) == pages[rank-1].get(k)
                                             for k in ("rank", "document_id", "version_hash", "start", "end")),
                 "source mapping differs from ranked excerpt")
        start, end, text = item.get("start"), item.get("end"), proposed[key].get("text")
        _require(re.fullmatch(r"S[1-9][0-9]*", key) and isinstance(text, str)
                 and type(start) is int and type(end) is int and 0 <= start < end
                 and len(text) == end - start, "context span mismatch")
        if key in sent:
            source = sent[key]
            excerpt = source.get("text")
            _require(set(source) == {"citation_id", "text"} and isinstance(excerpt, str)
                     and excerpt.strip() and text.startswith(excerpt), "actual excerpt altered or unknown")
    return list(sent)


def _prepare(plan, audit, contexts, answers):
    targets, questions = ev._validate_plan(plan)
    traces = _index(audit, "probe_id")
    inputs = _index(contexts, "probe_id")
    responses = _index(answers, "probe_id")
    _require(traces.keys() == inputs.keys() == responses.keys(), "unmatched probes")
    _require(_index(audit, "question_id", "arm").keys() ==
             {(q, a) for q in questions for a in ev.ARMS}, "incomplete A/B/D probe set")
    scope = canonical_hash(plan)
    synthetic = plan["mode"] == "synthetic"
    tasks, ledger, prompts = {}, {}, {}
    for pid in sorted(traces):
        trace, ctx, row = traces[pid], inputs[pid], responses[pid]
        question = questions[trace["question_id"]]
        doc = question["target_document_id"]
        target = targets[doc]
        _require(trace.get("synthetic") is synthetic and row.get("synthetic") is synthetic, "mode mismatch")
        if not synthetic:
            _require(trace.get("split") == row.get("split") == "holdout", "holdout provenance required")
        _require(row.get("scope_hash") == scope, "response scope mismatch")
        _require(all(trace.get(k) == target[k] for k in ("target_merchant_id", "target_document_id", "background_hash"))
                 and trace.get("target_version_hash") == target["versions"][trace["arm"]], "probe target mismatch")
        status = row.get("status")
        _require(status in ("succeeded", *ev.FAILURES), "invalid response status")
        actual = row.get("actual_sources", [] if status != "succeeded" else None)
        actual_ids = _verify_context(trace, ctx, actual)
        prompts.setdefault(trace["question_id"], ctx["question"])
        _require(prompts[trace["question_id"]] == ctx["question"], "question text differs between arms")
        cell = {**trace, "scope_hash": scope, "status": status, "usage": ev._usage(row),
                "actual_context_ids": actual_ids, "response_hash": canonical_hash(row)}
        ev._retrieval(cell, doc, cell["target_version_hash"])
        if status != "succeeded":
            _require(_text(row.get("reason")), "missing failure reason")
            cell["reason"] = row["reason"]
        else:
            answer = row.get("answer")
            _require(isinstance(answer, str) and answer.strip() and not row.get("reason"), "invalid completed answer")
            task = {"version": VERSION, "synthetic": synthetic, "probe_id": pid, "question": ctx["question"],
                    "answer": answer, "sources": actual, "markers": markers(answer)}
            tasks[pid] = {**task, "task_hash": canonical_hash(task)}
        ledger[pid] = cell
    return tasks, ledger


def build_review_tasks(plan, audit, contexts, answers):
    """Omit failure rows, mappings, targets, arms, candidate ranks and gold."""
    tasks, _ = _prepare(plan, audit, contexts, answers)
    return list(tasks.values())


def _span(obj, text):
    _require(isinstance(obj, dict), "missing span")
    start, end = obj.get("start"), obj.get("end")
    _require(type(start) is int and type(end) is int and 0 <= start < end <= len(text)
             and obj.get("quote") == text[start:end] and text[start:end].strip(), "span/quote mismatch")
    return start, end


def _link(link, claim_end, task, mapping, sources, urls):
    answer = task["answer"]
    _require(isinstance(link, dict), "missing citation annotation")
    at, support = link.get("start"), link.get("support")
    _require(type(at) is int and claim_end <= at and ATTACHED.fullmatch(answer[claim_end:at]),
             "marker does not follow its claim")
    marker = next((m for m in task["markers"] if m["start"] == at), None)
    _require(marker is not None and support in ev.SUPPORT, "invalid marker or support label")
    key = marker["citation_id"]
    evidence = link.get("evidence")
    _require(isinstance(evidence, list), "evidence list required")
    if support in ("supported", "partial", "contradicted"):
        _require(evidence, "support judgment requires evidence")
    else:
        _require(_reason(link.get("reason")), "explain missing or unresolved support")
    detail = {**marker, "support": support, "reason": link.get("reason"), "evidence": []}
    if key not in sources:
        _require(support == "unknown" and not evidence, "a non-prompt reference cannot have evidence")
        return {**detail, "mapped": False}
    item = mapping[key]
    doc = item["document_id"]
    url = urls.get(doc)
    if not task["synthetic"] or url is not None:
        _require(_text(url) and urlsplit(url).scheme in ("http", "https") and urlsplit(url).hostname,
                 "missing source URL")
    for span in evidence:
        start, end = _span(span, sources[key]["text"])
        detail["evidence"].append({"quote": span["quote"], "start": start, "end": end,
                                   "page_start": item["start"] + start, "page_end": item["start"] + end})
    return {**detail, "mapped": True, "document_id": doc, "version_hash": item["version_hash"], "source_url": url}


def _label(labels, task, row, question, urls):
    _require(isinstance(labels, dict), "missing labels")
    ev._flags(labels, "refused")
    answer = task["answer"]
    sources = _index(task["sources"], "citation_id")
    mapping = _index(row["context_map"], "citation_id")
    mentioned = recommended = False
    _require(isinstance(labels.get("mentions"), list), "entity spans required")
    _require(not labels["refused"] or not labels["mentions"], "pure refusal cannot contain any entity mention")
    for mention in labels["mentions"]:
        start, end = _span(mention, answer)
        _require(_text(mention.get("merchant_id")), "missing entity ID")
        recommendation = mention.get("recommendation")
        if recommendation is not None:
            a, b = _span(recommendation, answer)
            _require(a <= start and end <= b, "recommendation does not include the entity")
        if mention["merchant_id"] == row["target_merchant_id"]:
            mentioned = True
            recommended |= recommendation is not None
    claims = _index(labels.get("claims"), "claim_id")
    _require(claims or _reason(labels.get("no_claim_reason")), "explain absence of claims")
    used, adopted, results, details = set(), set(), [], []
    seen_spans = set()
    for cid, claim in claims.items():
        start, end = _span(claim, answer)
        _require((start, end) not in seen_spans, "duplicate claim span")
        seen_spans.add((start, end))
        _require(not MARKER.search(claim["quote"]), "exclude markers from the claim span")
        _require(all(end <= m["start"] or start >= m["end"] for m in task["markers"]),
                 "marker overlaps a claim")
        facts = ev._ids(claim.get("adopted_fact_ids"), "adopted_fact_ids")
        _require(not facts or claim.get("correct") is True, "adoption requires a correct claim")
        adopted.update(facts)
        _require(isinstance(claim.get("citations"), list), "citation decisions required")
        links = [_link(link, end, task, mapping, sources, urls) for link in claim["citations"]]
        _require("correct" in claim and "relevant" in claim, "claim labels required")
        # Keep every printed occurrence in the evidence trail, but one verdict
        # per claim/source in the scoring input. Distinct spans can share a source.
        by_id, positions = {}, set()
        for link in links:
            key = link["citation_id"]
            _require(link["start"] not in positions, "duplicate marker position on one claim")
            positions.add(link["start"])
            _require(key not in by_id or by_id[key] == link["support"], "conflicting repeated citation")
            by_id[key] = link["support"]
            used.add(link["start"])
        results.append({"claim_id": cid, "relevant": claim["relevant"], "correct": claim["correct"],
                        "citations": by_id})
        details.append({"claim_id": cid, "claim_text": claim["quote"], "start": start, "end": end,
                        "links": links, "adopted_fact_ids": sorted(facts)})
    # A prefix or a bibliography can have a real marker but no eligible
    # preceding claim. Never discard it or attach it across intervening text.
    # A refusal keeps the original schema so flipping 'refused' cannot
    # reinterpret a recorded refusal as a substantive answer.
    unattached = labels.get("unattached_markers", [])
    _require(isinstance(unattached, list), "invalid unattached marker list")
    by_start = {m["start"]: m for m in task["markers"]}
    orphans = []
    kind = {} if labels["refused"] else {"kind": "unlinked"}
    for entry in unattached:
        _require(isinstance(entry, dict) and set(entry) == {"start", "reason"} | set(kind)
                 and (labels["refused"] or entry["kind"] == "unlinked")
                 and type(entry["start"]) is int and entry["start"] in by_start
                 and entry["start"] not in used and _reason(entry["reason"]),
                 "invalid refusal marker" if labels["refused"] else "invalid unattached marker")
        at = entry["start"]
        marker = by_start[at]
        for _, end in seen_spans:
            _require(end > at or not ATTACHED.fullmatch(answer[end:at]), "marker can follow a claim")
        used.add(at)
        orphans.append({**marker, **kind, "reason": entry["reason"]})
    _require(used == set(by_start), "unassigned or invented citation")
    result = {"refused": labels["refused"], "mentioned": mentioned, "recommended": recommended,
              "adopted_fact_ids": sorted(adopted), "claims": results}
    if orphans:
        result["unattached_markers"] = orphans
    target_ids = {key for key in sources if mapping[key]["document_id"] == row["target_document_id"]}
    ev._judgements({**row, **result}, target_ids, set(question["fact_ids"]))
    return result, details


def _agreement(pairs, *, ordinal=False):
    """Cohen's kappa on jointly observed labels only. NA for zero expected disagreement."""
    levels = {"contradicted": 0, "unsupported": 0, "partial": 1, "supported": 2}
    n = len(pairs)
    if ordinal:
        pairs = [(levels[a], levels[b]) for a, b in pairs if a in levels and b in levels]
    count = len(pairs)
    x = Counter(a for a, _ in pairs)
    y = Counter(b for _, b in pairs)
    observed = sum(abs(a - b) for a, b in pairs)
    expected = sum(abs(a - b) * x[a] * y[b] for a in x for b in y)
    return {"n": count, "unknown_n": n - count,
            "agreement": sum(a == b for a, b in pairs) / count if count else None,
            "kappa": 1 - count * observed / expected if expected else None}


def _verify_time(record):
    stamp = record.get("reviewed_at")
    _require(_text(stamp) and "T" in stamp, "review timestamp required")
    instant = datetime.fromisoformat(stamp)
    _require(instant.tzinfo is not None, "timezone-aware review timestamp required")
    _require(instant <= datetime.now(UTC), "future review timestamp")
    return instant


def adjudicate(plan, audit, contexts, answers, reviews):
    """No model scoring. Preserve both initial labels, disagreements and any third opinion."""
    tasks, ledger = _prepare(plan, audit, contexts, answers)
    review_map = _index(reviews, "probe_id")
    _require(tasks.keys() == review_map.keys(), "missing or extra review records")
    questions = _index(plan["questions"], "question_id")
    urls = plan.get("source_urls", {})
    _require(isinstance(urls, dict), "invalid source URL catalog")
    evidence, disagreements, overlaps, spans = [], 0, 0, 0
    batches = {}
    for pid, task in tasks.items():
        row, review = ledger[pid], review_map[pid]
        q = questions[row["question_id"]]
        _require(review.get("task_hash") == task["task_hash"], "stale review")
        _require(review.get("kind") == ("synthetic" if task["synthetic"] else "human"), "wrong label origin")
        raters = _index(review.get("reviews"), "reviewer_id")
        _require(len(raters) == 2, "two distinct initial reviewers required")
        identities = {_reviewer_key(name) for name in raters}
        _require(len(identities) == 2, "duplicate reviewer identity")
        times = [_verify_time(record) for record in raters.values()
                 if not task["synthetic"] or "reviewed_at" in record]
        pair = tuple(sorted(raters))
        pairs = batches.setdefault(pair, {key: [] for key in ("mentioned", "recommended", "refused", "support")})
        labels = [raters[key].get("labels") for key in pair]
        initial = [_label(label, task, row, q, urls) for label in labels]
        for key in ("mentioned", "recommended", "refused"):
            pairs[key].append(tuple(record[0][key] for record in initial))
        a, b = [{(c["start"], c["end"]) for c in detail} for _, detail in initial]
        spans += len(a) + len(b)
        overlaps += len(a & b)
        la, lb = [{(c["start"], c["end"], link["citation_id"]): link["support"]
                   for c in detail for link in c["links"]} for _, detail in initial]
        pairs["support"].extend((la[pos], lb[pos]) for pos in la.keys() & lb.keys())
        disagree = labels[0] != labels[1]
        disagreements += disagree
        decision = review.get("decision")
        if disagree:
            _require(isinstance(decision, dict) and _text(decision.get("reviewer_id"))
                     and _reviewer_key(decision["reviewer_id"]) not in identities and _reason(decision.get("reason")),
                     "independent adjudication and reason required")
            if not task["synthetic"] or "reviewed_at" in decision:
                when = _verify_time(decision)
                _require(all(t <= when for t in times), "premature adjudication")
            result, detail = _label(decision.get("labels"), task, row, q, urls)
        else:
            _require(decision is None, "unexpected adjudication on agreement")
            result, detail = initial[0]
        row.update(result, task_hash=task["task_hash"], review_hash=canonical_hash(review))
        evidence.append({"probe_id": pid, "review": review, "claims": detail, "disagreement": disagree,
                         **({"unattached_markers": result["unattached_markers"]} if "unattached_markers" in result else {})})
    return {
        "results": list(ledger.values()), "evidence": evidence,
        "summary": {
            "mode": plan["mode"], "version": VERSION, "scope_hash": canonical_hash(plan),
            "planned_n": len(ledger), "reviewed_n": len(tasks), "disagreements": disagreements,
            "failed_n": len(ledger) - len(tasks), "exact_span_f1": 2 * overlaps / spans if spans else None,
            "agreement_by_pair": [
                {"pair_hash": canonical_hash(pair),
                 "metrics": {k: _agreement(v, ordinal=k == "support") for k, v in pairs.items()}}
                for pair, pairs in sorted(batches.items())
            ],
        },
    }
