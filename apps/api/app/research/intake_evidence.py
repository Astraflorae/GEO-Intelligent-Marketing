"""Cross-table checks missing from the structural T01 validator. Never label new facts."""
from collections import Counter
from datetime import UTC, date, datetime
import math
import operator
import re
from urllib.parse import urlsplit

from . import dataset
from .manifest import canonical_hash


def _compact(s):
    return re.sub(r"[\W_]+", "", dataset.normalized_text(s).casefold())


def _number(x):
    return type(x) in (int, float) and math.isfinite(x)


def _forbidden_field(value):
    if isinstance(value, list):
        return any(_forbidden_field(x) for x in value)
    if isinstance(value, dict):
        return any(_compact(k) in {"gold", "goldanswer", "answer", "referenceresponse", "expectedanswer"}
                   or _forbidden_field(v) for k, v in value.items())
    return False


def _same(a, b):
    return a == b if _number(a) and _number(b) else canonical_hash(a) == canonical_hash(b)


def compare(need, fact):
    """True/False require the same attribute, unit and conditions. None means indeterminate."""
    if not fact or fact["attribute"] != need.get("attribute"):
        return None
    if need.get("unit") is not None and need["unit"] != fact.get("unit"):
        return None
    cond = fact.get("condition", {})
    for key, value in need.get("condition", {}).items():
        if value in (None, "unknown") or not _same(value, cond.get(key)):
            return None
    x, op, y = fact.get("normalized_value"), need.get("operator"), need.get("value")
    if x in (None, "unknown"):
        return None
    if op == "known":
        return True
    if _number(x) and (need.get("unit") != fact.get("unit") or
                       (cond.get("approximate") and not need.get("condition", {}).get("approximate"))):
        return None
    if op == "eq" and y is not None:
        if type(x) is not type(y) and not (_number(x) and _number(y)):
            return None
        return _same(x, y)
    if op == "between" and _number(x) and isinstance(y, list) and len(y) == 2 and all(map(_number, y)):
        return y[0] <= x <= y[1] if y[0] <= y[1] else None
    ops = {"lt": operator.lt, "lte": operator.le, "gt": operator.gt, "gte": operator.ge}
    return ops[op](x, y) if op in ops and _number(x) and _number(y) else None


def coverage(needs, ids, facts, product_id):
    """Check the cited IDs only. A missing witness can never establish a hard negative."""
    if not needs or not ids or len(set(ids)) != len(ids):
        return "unresolved"
    refs = [facts.get(i) for i in ids]
    if any(not f or f.get("product_id") != product_id for f in refs):
        return "unresolved"
    matrix = [[compare(c, f) for f in refs] for c in needs]
    if any(all(v is None for v in col) for col in zip(*matrix)):
        return "unresolved"
    if any(True in row and False in row for row in matrix):
        return "conflicting"
    if all(True in row for row in matrix):
        return "supported"
    return "contradicted" if any(False in row for row in matrix) else "unresolved"


_MEASURE = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|mg|g|cm|mm|克|千克|毫米|厘米)(?![a-z])")


def _check_raw(f):
    span, raw = f.get("evidence_span"), f.get("raw_value")
    if not (isinstance(span, dict) and span.get("offset_unit") == "unicode_codepoint"
            and isinstance(raw, str) and raw.strip() and raw in span.get("quote", "")):
        return False
    if f["attribute"] not in {"weight_g", "length_mm", "width_mm", "height_mm"}:
        return True
    if re.search(r"≈|约|左右", span["quote"]) and f["condition"].get("approximate") is not True:
        return False
    quote = dataset.normalized_text(span["quote"]).casefold()
    values = list(_MEASURE.finditer(quote))
    if len(values) != 1 or [values[0].groups()] != _MEASURE.findall(dataset.normalized_text(raw).casefold()):
        return False
    if re.search(r"(?:[-−–—.~]|\d[,/至])\s*$", quote[:values[0].start()]):
        return False
    number, unit = values[0].groups()
    unit = {"克": "g", "千克": "kg", "毫米": "mm", "厘米": "cm"}.get(unit, unit)
    try:
        return _same(dataset.normalize_measurement(number, unit, f["attribute"]), f["normalized_value"])
    except ValueError:
        return False


def _check_page(doc, root, merchant):
    if not root or root.get("document_id") != doc["document_id"] or any(
            root.get(k) != doc.get(k) for k in ("source_url", "observed_at", "observed_at_precision",
                                                "http_status", "content_scope")):
        yield "source_root_binding"
    if (not root or root.get("full_snapshot_stored") is not True
            or not isinstance(doc.get("full_text_hash"), str)
            or not re.fullmatch("[a-f0-9]{64}", doc["full_text_hash"])
            or root.get("full_text_hash") != doc["full_text_hash"]):
        yield "snapshot_not_bound"
    domains = merchant.get("official_domains")
    if (not isinstance(domains, list) or not domains
            or not all(isinstance(d, str) and d == d.strip() and d and not re.search(r"[\s/:@?#*]", d)
                       for d in domains)
            or urlsplit(doc["source_url"]).hostname not in domains):
        yield "domain_not_registered"
    if doc.get("role") not in {"target", "background"}:
        yield "page_role_unassigned"
    if doc.get("role") == "target" and doc.get("page_type") != "product":
        yield "target_not_product"
    if doc.get("role") in {"target", "background"}:
        keys = {"research_use", "local_retention"}
        if doc["role"] == "target":
            keys.add("adaptation")
        if any(merchant.get("rights", {}).get(k) != "approved" for k in keys):
            yield "merchant_rights_not_confirmed"
        if not root or root.get("manual_confirmation") != "approved":
            yield "capture_not_verified"


_LABEL = re.compile(
    r"""(?<![a-z0-9])(?:target[ _-]?(?:merchant|document)[ _-]?id|(?:merchant|document|fact|probe|reviewer|question)[ _-]?id"""
    r"""|expected[ _-]?evidence[ _-]?ids?|natural[ _-]?recommendation|gold(?:[ _-]?answer)?|should[ _-]?repair"""
    r"""|internal[ _-]?fault|ground[ _-]?truth|目标商家|目标文档|实验臂|标准答案|参考答案|正确答案|金标)"""
    r"""["'\]\s]*[:=]|(?<![a-z0-9])arm["'\]\s]*[:=]["'\s]*[abd](?![a-z0-9])"""
)


def _identifying_codes(values):
    # A short code like "2", "BT" or "USB" often belongs to a natural product question.
    for raw in values:
        if raw:
            value = _compact(raw)
            if len(value) >= (8 if value.isdecimal() else 6):
                yield value


def _question_checks(tables, private, products, docs, facts):
    qs = tables["queries_dev"] + private
    by_id = {c["question_id"]: c for c in tables["competition"]}
    if set(by_id) != {q["question_id"] for q in qs}:
        yield "competition_scope_mismatch"
    if any(docs[q["target_document_id"]].get("role") != "target" for q in tables["queries_dev"]):
        yield "dev_target_unassigned"
    if private and {q["target_document_id"] for q in private} != {
            key for key, d in docs.items() if d.get("role") == "target"}:
        yield "uncovered_target"
    # Keep model names such as M520, but do not expand opaque short codes into substring bans.
    hidden = {_compact(alias) for m in tables["merchants"] for alias in
              [m["name"], *m.get("aliases", []), *m.get("official_domains", [])] if alias}
    for p in products.values():
        for raw in (p.get("model"), p.get("sku")):
            if raw:
                code = _compact(raw)
                if (len(code) >= (8 if code.isdecimal() else 4) or re.fullmatch(r"[a-z]\d\d", code)):
                    hidden.add(code)
    keys = [*docs, *products, *facts, *(m["merchant_id"] for m in tables["merchants"])]
    hidden.update(_identifying_codes(keys))
    if any(not isinstance(v, str) or v != v.strip() for v in keys):
        yield "untrimmed_record_id"
    dev = {_compact(q[k]) for q in tables["queries_dev"] for k in ("text", "query_family_id")}
    seen = set()
    for q in qs:
        text = _compact(q["text"])
        qid = _compact(q["question_id"])
        if any(q[k] != q[k].strip() for k in ("question_id", "text", "query_family_id")):
            yield "untrimmed_question"
        if q["split"] == "holdout":
            if type(q.get("natural_recommendation")) is not bool:
                yield "recommendation_preregistration_required"
            if "reviewed_at" in q and not dataset._time_ok(q["reviewed_at"]):
                yield "question_review_time_invalid"
        if not text or any(alias and (alias in text or alias in qid) for alias in hidden):
            yield "question_identity_hint"
        if _LABEL.search(dataset.normalized_text(q["text"]).casefold()):
            yield "embedded_evaluation_label"
        if text in seen or (q.get("split") == "holdout" and _compact(q["query_family_id"]) in dev):
            yield "normalized_question_overlap"
        seen.add(text)
        if _forbidden_field(q) or set(q) - {
                     "question_id", "text", "split", "origin", "query_family_id", "intent", "constraints",
                     "target_document_id", "target_merchant_id", "expected_evidence_ids", "review_status",
                     "usage_status", "competition_status", "answerability", "notes", "reviewer_id",
                     "reviewed_at", "natural_recommendation"} or any(
                set(c) - {"attribute", "operator", "value", "unit", "condition"} for c in q["constraints"]):
            yield "unregistered_question_field"
        target = docs[q["target_document_id"]]["product_id"]
        if q.get("usage_status") != "approved":
            yield "question_use_pending"
        if coverage(q["constraints"], q["expected_evidence_ids"], facts, target) != "supported":
            yield "target_constraints_unresolved"
        group = by_id.get(q["question_id"], {})
        candidates = group.get("candidates", [])
        ids = [c["product_id"] for c in candidates]
        if target in ids or len(set(ids)) != len(ids):
            yield "competition_identity_collision"
        others = {products[i]["merchant_id"] for i in ids if i in products} - {q["target_merchant_id"]}
        if len(others) < 2:
            yield "fewer_than_two_other_brands_listed"
        for c in candidates:
            state = coverage(q["constraints"], c.get("evidence_ids"), facts, c["product_id"])
            if c.get("review_status") != "approved" or c.get("status") not in {
                    "satisfies", "does_not_satisfy", "partial", "unknown"}:
                yield "competition_candidate_not_reviewed"
            if c.get("status") == "satisfies" and state != "supported":
                yield "satisfying_constraints_unproved"
            if c.get("role") == "hard_distractor" and state != "contradicted":
                yield "distractor_without_counterexample"
            if c.get("status") == "pending" and state != "supported":
                yield "pending_candidate_not_affirmative"


def evidence_issues(tables, private, config, day: date):
    """Run after structural validation. Emit codes only, never private prompts or labels."""
    merchant = {r["merchant_id"]: r for r in tables["merchants"]}
    products = {r["product_id"]: r for r in tables["products"]}
    docs = {r["document_id"]: r for r in tables["documents"]}
    roots = {r["provenance_id"]: r for r in tables["provenance"]}
    facts = {r["fact_id"]: r for r in tables["facts"]}
    if set(roots) != {d["source_root_id"] for d in docs.values()}:
        yield "orphan_provenance"
    markets = {m.get("market_segment") for m in merchant.values() if m.get("selected") is True}
    if len(markets) != 1 or not all(markets):
        yield "market_not_confirmed"
    for p in products.values():
        if p["region"] != config["region"] or merchant[p["merchant_id"]].get("region") != p["region"]:
            yield "region_outside_plan"
        if not p.get("sku") and not (p.get("identity_basis") or "").strip():
            yield "sku_or_identity_basis_missing"
        if p.get("variant") == "unresolved":
            yield "product_variant_pending"
    for doc in docs.values():
        yield from _check_page(doc, roots.get(doc["source_root_id"]), merchant[doc["merchant_id"]])
        captured = (date.fromisoformat(doc["observed_at"])
                    if doc.get("observed_at_precision") == "date"
                    else datetime.fromisoformat(doc["observed_at"]).astimezone(UTC).date())
        if captured > day:
            yield "future_capture"
    if any(n > 1 for n in Counter(d["normalized_text_hash"] for d in docs.values()).values()):
        yield "duplicate_index_content"
    for f in facts.values():
        d, p = docs[f["document_id"]], products[f["product_id"]]
        if not _check_raw(f):
            yield "raw_value_or_unit_unbound"
        if any(f.get(k) != d.get(k) for k in ("observed_at", "observed_at_precision")):
            yield "fact_capture_mismatch"
        scope = f.get("condition") or {}
        if (scope.get("variant", p.get("variant")) != p.get("variant")
                or f.get("variant", p.get("variant")) != p.get("variant")
                or scope.get("sku_binding") == "pending_identity_resolution"):
            yield "fact_variant_unresolved"
        if f.get("conflict_status") not in {"none", "resolved", "no_conflict"}:
            yield "fact_conflict_not_cleared"
        if ((f.get("valid_from") and day < date.fromisoformat(f["valid_from"])) or
                (f.get("valid_until") and day > date.fromisoformat(f["valid_until"]))):
            yield "fact_outside_validity"
    yield from _question_checks(tables, private, products, docs, facts)
