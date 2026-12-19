"""Pure file contracts for the wireless-mouse research dataset."""

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TABLES = ("merchants", "products", "documents", "facts", "queries_dev", "provenance", "competition")
IDS = {"merchants": "merchant_id", "products": "product_id", "documents": "document_id", "facts": "fact_id", "queries_dev": "question_id", "provenance": "provenance_id", "competition": "question_id"}
ATTRIBUTES = {
    "brand": "string", "product_name": "string", "model": "string", "sku": "string",
    "series": "string", "region": "string", "variant": "string",
    "wireless_2_4ghz": "boolean", "bluetooth": "boolean", "bluetooth_version": "string",
    "dual_mode": "boolean", "multi_mode": "boolean", "connected_device_count": "integer",
    "device_switching": "boolean", "receiver_type": "string", "weight_g": "number",
    "length_mm": "number", "width_mm": "number", "height_mm": "number",
    "dpi_min": "number", "dpi_max": "number", "dpi_default": "number", "adjustable_dpi": "boolean",
    "dpi_steps": "array", "button_count": "integer", "silent_click": "boolean",
    "ergonomic_design": "string", "left_right_hand": "string", "color": "string",
    "power_type": "string", "battery_type": "string", "rechargeable": "boolean",
    "charging_interface": "string", "battery_life": "number", "battery_life_conditions": "string",
    "windows_support": "boolean", "macos_support": "boolean", "linux_support": "boolean",
    "tablet_support": "boolean", "mobile_support": "boolean", "official_price": "number",
    "currency": "string", "price_date": "string", "warranty_period": "string", "intended_scenario": "string",
}


def normalized_text(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


def text_hash(text):
    return hashlib.sha256(normalized_text(text).encode("utf-8")).hexdigest()


def canonical_url(url):
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise ValueError("public HTTP(S) URL required")
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in {"gclid", "fbclid"}]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", urlencode(sorted(query)), ""))


def product_key(product):
    return tuple(normalized_text(str(product.get(k) or "")).casefold()
                 for k in ("merchant_id", "model", "sku", "region", "variant"))


def product_url_groups(documents):
    groups = defaultdict(list)
    for doc in documents:
        if doc.get("product_id"):
            groups[doc["product_id"]].append(doc["document_id"])
    return {key: sorted(ids) for key, ids in groups.items() if len(ids) > 1}


def duplicate_content_groups(documents):
    groups = defaultdict(list)
    for doc in documents:
        if doc.get("normalized_text_hash"):
            groups[doc["normalized_text_hash"]].append(doc["document_id"])
    return [sorted(ids) for ids in groups.values() if len(ids) > 1]


def page_status(text, model=None, page_type="product"):
    text = normalized_text(text)
    if not text:
        return "failed_empty"
    if len(text) < 40 or re.fullmatch(r"(加载中|Loading|请启用JavaScript)[.。…\s]*", text, re.I):
        return "failed_dynamic_shell"
    if page_type != "product":
        return "support_document" if page_type in {"manual", "faq", "support"} else "failed_not_product"
    if not model or model.casefold() not in text.casefold():
        return "failed_model_missing"
    return "readable"


def normalize_measurement(value, unit, attribute):
    scales = {"weight_g": {"g": "1", "kg": "1000", "mg": "0.001"},
              "length_mm": {"mm": "1", "cm": "10"}, "width_mm": {"mm": "1", "cm": "10"},
              "height_mm": {"mm": "1", "cm": "10"}}
    if attribute not in scales or unit not in scales[attribute]:
        raise ValueError("unsupported measurement unit")
    result = Decimal(str(value)) * Decimal(scales[attribute][unit])
    if not result.is_finite() or result <= 0:
        raise ValueError("positive finite measurement required")
    return float(result)


def fact_groups(facts):
    groups = defaultdict(list)
    for fact in facts:
        key = (fact.get("product_id"), fact.get("attribute"),
               json.dumps(fact.get("condition"), sort_keys=True, ensure_ascii=False),
               fact.get("valid_from"), fact.get("valid_until"))
        groups[key].append(fact)
    return list(groups.values())


def conflicting_fact_ids(facts):
    conflicts = set()
    for group in fact_groups(facts):
        values = {json.dumps(f.get("normalized_value"), sort_keys=True, ensure_ascii=False)
                  for f in group if f.get("normalized_value") is not None}
        if len(values) > 1:
            conflicts.update(f["fact_id"] for f in group if f.get("fact_id"))
    return sorted(conflicts)


def known_value(product_id, attribute, facts):
    values = [f.get("normalized_value") for f in facts
              if f.get("product_id") == product_id and f.get("attribute") == attribute]
    return values[0] if len(values) == 1 else None


def retrieval_input(question):
    return {"question_id": question["question_id"], "text": question["text"]}


def load_dataset(directory):
    directory = Path(directory)
    tables = {}
    for name in TABLES:
        path = directory / (name + ".jsonl")
        tables[name] = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()] if path.exists() else []
    return tables


def _time_ok(value, precision=None):
    try:
        if precision == "date":
            return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)) and datetime.fromisoformat(value) is not None
        return datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is not None
    except (TypeError, ValueError, AttributeError):
        return False


def question_issues(dev, holdout, merchants):
    issues = []
    aliases = [alias.casefold() for m in merchants for alias in m.get("aliases", [m.get("name", "")]) if alias]
    all_questions = dev + holdout
    ids = Counter(q.get("question_id") for q in all_questions)
    for qid, count in ids.items():
        if not qid or count > 1:
            issues.append(("question_duplicate_id", qid))
    for collection in (dev, holdout):
        for index, left in enumerate(collection):
            for right in collection[index + 1:]:
                if normalized_text(left.get("text", "")) == normalized_text(right.get("text", "")):
                    issues.append(("question_duplicate_text", right.get("question_id")))
    for q in all_questions:
        text = q.get("text", "")
        if not text.strip():
            issues.append(("question_empty", q.get("question_id")))
        if "http://" in text.lower() or "https://" in text.lower() or any(a in text.casefold() for a in aliases):
            issues.append(("question_target_leak", q.get("question_id")))
        if q.get("gold_answer") or q.get("answer"):
            issues.append(("gold_in_question_input", q.get("question_id")))
    for left in dev:
        for right in holdout:
            a, b = normalized_text(left.get("text", "")), normalized_text(right.get("text", ""))
            if a == b:
                issues.append(("question_exact_overlap", right.get("question_id")))
            elif SequenceMatcher(None, a, b).ratio() >= 0.8:
                issues.append(("question_near_overlap", right.get("question_id")))
            if left.get("query_family_id") and left.get("query_family_id") == right.get("query_family_id"):
                issues.append(("question_family_overlap", right.get("question_id")))
    return issues


def competition_issues(rows, questions, products, facts, merchants):
    issues = []
    product_map = {p["product_id"]: p for p in products}
    fact_map = {f["fact_id"]: f for f in facts}
    core = {m["merchant_id"] for m in merchants if m.get("selected")}
    by_question = {row["question_id"]: row for row in rows}
    for q in questions:
        row = by_question.get(q["question_id"], {})
        candidates = row.get("candidates", [])
        other = core - {q.get("target_merchant_id")}
        supported_brands = set()
        hard = False
        for c in candidates:
            p = product_map.get(c.get("product_id"), {})
            evidence = [fact_map.get(fid) for fid in c.get("evidence_ids", [])]
            evidence_ok = bool(evidence) and all(f and f.get("product_id") == c.get("product_id") for f in evidence)
            # Coverage is an independently reviewed assertion, never inferred from brand names.
            if c.get("status") == "satisfies" and evidence_ok and c.get("review_status") == "approved":
                supported_brands.add(p.get("merchant_id"))
            if c.get("role") == "hard_distractor" and c.get("status") in {"partial", "does_not_satisfy"} and evidence_ok and c.get("review_status") == "approved":
                hard = True
        if not other <= supported_brands or not hard:
            issues.append(("competition_incomplete", q["question_id"]))
    return issues


def validate_dataset(tables, holdout=None):
    tables = {name: tables.get(name, []) for name in TABLES}
    holdout = holdout or []
    errors, blockers, warnings = [], [], []
    for table in TABLES:
        seen = set()
        for row in tables.get(table, []):
            rid = row.get(IDS[table])
            if not rid or rid in seen:
                errors.append(("missing_or_duplicate_id", f"{table}:{rid}"))
            seen.add(rid)
    merchants = {m["merchant_id"]: m for m in tables["merchants"] if m.get("merchant_id")}
    products = {p["product_id"]: p for p in tables["products"] if p.get("product_id")}
    docs = {d["document_id"]: d for d in tables["documents"] if d.get("document_id")}
    roots = {p["provenance_id"]: p for p in tables["provenance"] if p.get("provenance_id")}
    keys = set()
    for p in products.values():
        if p.get("merchant_id") not in merchants or not p.get("model") or not p.get("region"):
            errors.append(("product_identity", p["product_id"]))
        if product_key(p) in keys:
            errors.append(("duplicate_product_identity", p["product_id"]))
        keys.add(product_key(p))
    for d in docs.values():
        p = products.get(d.get("product_id"))
        if not p or d.get("merchant_id") != p.get("merchant_id") or d.get("region") != p.get("region"):
            errors.append(("document_product_region", d["document_id"]))
        try:
            if canonical_url(d.get("source_url", "")) != d.get("canonical_url"):
                errors.append(("canonical_url", d["document_id"]))
        except ValueError:
            errors.append(("invalid_url", d["document_id"]))
        if not _time_ok(d.get("observed_at"), d.get("observed_at_precision")):
            errors.append(("document_time", d["document_id"]))
        if d.get("content_scope") == "short_excerpt":
            if text_hash(d.get("excerpt", "")) != d.get("normalized_text_hash"):
                errors.append(("excerpt_hash_mismatch", d["document_id"]))
            blockers.append(("full_corpus_unavailable", d["document_id"]))
        if d.get("source_root_id") not in roots:
            errors.append(("document_source_root", d["document_id"]))
        rights = d.get("rights", {})
        if rights.get("research_use") != "approved":
            blockers.append(("research_rights_pending", d["document_id"]))
        if d.get("usage_status") == "approved" and rights.get("research_use") != "approved":
            errors.append(("rights_false_approval", d["document_id"]))
        if d.get("fetch_status") != "success":
            blockers.append(("document_not_fetched", d["document_id"]))
        if d.get("content_status") not in {"readable", "support_document"}:
            blockers.append(("document_not_readable", d["document_id"]))
        if "text" in d and page_status(d["text"], p.get("model") if p else None, d.get("page_type", "product")).startswith("failed"):
            errors.append(("invalid_full_text", d["document_id"]))
    for f in tables["facts"]:
        d, p = docs.get(f.get("document_id")), products.get(f.get("product_id"))
        fid = f.get("fact_id")
        if not d or not p or d.get("product_id") != f.get("product_id") or f.get("merchant_id") != p.get("merchant_id"):
            errors.append(("fact_product_binding", fid))
            continue
        if f.get("region") != p.get("region") or f.get("model") != p.get("model") or f.get("sku") != p.get("sku"):
            errors.append(("fact_sku_region", fid))
        evidence_ok = bool(f.get("evidence_span") and f.get("source_hash") and f.get("source_url") == d.get("source_url")
                           and f.get("source_root_id") == d.get("source_root_id"))
        if not evidence_ok:
            errors.append(("fact_source_missing", fid))
        if d.get("content_scope") == "short_excerpt":
            span = f.get("evidence_span")
            excerpt = d.get("excerpt", "")
            if isinstance(span, dict):
                start, end = span.get("start"), span.get("end")
                span_ok = (type(start) is int and type(end) is int and 0 <= start < end <= len(excerpt)
                           and excerpt[start:end] == span.get("quote") and span.get("scope") == "short_excerpt")
            else:
                span_ok = isinstance(span, str) and bool(span) and span in excerpt
            if not span_ok:
                errors.append(("evidence_excerpt_mismatch", fid))
        if f.get("source_hash") != d.get("normalized_text_hash"):
            errors.append(("fact_source_hash", fid))
        if not _time_ok(f.get("observed_at"), f.get("observed_at_precision")):
            errors.append(("fact_time", fid))
        if f.get("attribute") not in ATTRIBUTES:
            errors.append(("unknown_attribute", fid))
        value, attribute = f.get("normalized_value"), f.get("attribute")
        kind = ATTRIBUTES.get(attribute)
        type_ok = value is None or ((kind == "boolean" and type(value) is bool) or (kind == "integer" and type(value) is int)
                   or (kind == "number" and type(value) in {int, float}) or (kind == "string" and isinstance(value, str))
                   or (kind == "array" and isinstance(value, list)))
        if not type_ok:
            errors.append(("fact_value_type", fid))
        expected_unit = "g" if attribute == "weight_g" else "mm" if attribute in {"length_mm", "width_mm", "height_mm"} else "dpi" if attribute in {"dpi_min", "dpi_max", "dpi_default"} else None
        if expected_unit and f.get("unit") != expected_unit:
            errors.append(("fact_unit", fid))
        if expected_unit and value is not None and (type(value) not in {int, float} or not 0 < value < 100000):
            errors.append(("fact_numeric_range", fid))
        if attribute == "weight_g" and not isinstance(f.get("condition"), dict):
            errors.append(("weight_condition_missing", fid))
        if attribute == "official_price" and (not f.get("condition", {}).get("channel") or not f.get("valid_from")):
            errors.append(("price_scope_missing", fid))
        if f.get("verification_status") == "verified" and (not evidence_ok or not f.get("reviewer_id")):
            errors.append(("unreviewed_verified_fact", fid))
        if f.get("usage_status") == "approved" and d.get("rights", {}).get("research_use") != "approved":
            errors.append(("fact_rights_false_approval", fid))
        if f.get("verification_status") != "verified":
            blockers.append(("fact_review_pending", fid))
    conflicts = conflicting_fact_ids(tables["facts"])
    for f in tables["facts"]:
        if f.get("fact_id") in conflicts:
            blockers.append(("fact_conflict", f["fact_id"]))
            if f.get("conflict_status") != "conflict":
                errors.append(("unmarked_fact_conflict", f["fact_id"]))
    queries = tables["queries_dev"]
    for q in queries + holdout:
        if q.get("target_document_id") not in docs or q.get("target_merchant_id") not in merchants:
            errors.append(("query_target_missing", q.get("question_id")))
        elif docs[q["target_document_id"]].get("merchant_id") != q.get("target_merchant_id"):
            errors.append(("query_target_binding", q.get("question_id")))
        if not q.get("query_family_id") or not q.get("intent") or not isinstance(q.get("constraints"), list):
            errors.append(("query_schema", q.get("question_id")))
        if any(fid not in {f["fact_id"] for f in tables["facts"]} for fid in q.get("expected_evidence_ids", [])):
            errors.append(("query_evidence_missing", q.get("question_id")))
    errors.extend(question_issues(queries, holdout, list(merchants.values())))
    blockers.extend(competition_issues(tables["competition"], queries + holdout, list(products.values()), tables["facts"], list(merchants.values())))
    if len(holdout) != 30 or any(q.get("review_status") != "approved" for q in holdout):
        blockers.append(("holdout_unsealed", "independent evaluator required"))
    if len([m for m in merchants.values() if m.get("selected")]) != 3:
        blockers.append(("merchant_selection_incomplete", "three core merchants required"))
    targets = sum(d.get("role") == "target" for d in docs.values())
    background = sum(d.get("role") == "background" for d in docs.values())
    if not 6 <= targets <= 10 or not 30 <= background <= 50:
        blockers.append(("corpus_size_incomplete", f"target={targets},background={background}"))
    dupes = duplicate_content_groups(list(docs.values()))
    if dupes:
        warnings.append(("shared_content_keep_provenance", dupes))
    canon = Counter(d.get("canonical_url") for d in docs.values())
    for url, count in canon.items():
        if count > 1:
            errors.append(("duplicate_canonical_document", url))
    return {"structurally_valid": not errors, "research_ready": not errors and not blockers,
            "errors": errors, "blockers": blockers, "warnings": warnings,
            "counts": {name: len(tables[name]) for name in TABLES},
            "conflicting_fact_ids": conflicts, "duplicate_content_groups": dupes,
            "attribute_coverage": dict(sorted(Counter(f["attribute"] for f in tables["facts"]).items()))}


def seal_holdout(questions, tables, reviewer_id):
    if not reviewer_id or any(q.get("split") != "holdout" or q.get("review_status") != "approved" for q in questions):
        raise ValueError("independent reviewed holdout required")
    if len(questions) != 30 or len({q.get("question_id") for q in questions}) != 30:
        raise ValueError("exactly thirty unique holdout questions required")
    expected = {m["merchant_id"] for m in tables["merchants"] if m.get("selected")}
    allocation = Counter(q.get("target_merchant_id") for q in questions)
    if set(allocation) != expected or any(n != 10 for n in allocation.values()):
        raise ValueError("ten questions per core merchant required")
    report = validate_dataset(tables, questions)
    if report["errors"] or any(code == "competition_incomplete" for code, _ in report["blockers"]):
        raise ValueError("holdout schema, leakage or competition checks failed")
    payload = sorted(questions, key=lambda q: q["question_id"])
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    return {"status": "sealed", "count": 30, "sha256": digest, "reviewer_id": reviewer_id,
            "independence": "reviewer_attested_not_automatically_proven"}
