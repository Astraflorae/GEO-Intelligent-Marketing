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
        # A deliberately empty table is distinct from a missing or misspelled input.
        tables[name] = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
        if any(not isinstance(row, dict) for row in tables[name]):
            raise ValueError(f"{path.name}: JSON objects required")
    return tables


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def _approved_fact(fact):
    return (fact.get("verification_status") == "verified" and _nonempty(fact.get("reviewer_id"))
            and fact.get("usage_status") == "approved" and fact.get("normalized_value") is not None
            and fact.get("conflict_status") != "conflict")


def approved_page(doc):
    """Corpus eligibility only. A patch also requires separate adaptation permission."""
    rights = doc.get("rights", {})
    return (doc.get("origin") != "synthetic" and doc.get("role") in {"target", "background"}
            and doc.get("content_scope") == "full_text" and _nonempty(doc.get("text"))
            and doc.get("normalized_text_hash") == text_hash(doc["text"])
            and (not doc.get("full_text_hash") or doc["full_text_hash"] == hashlib.sha256(doc["text"].encode()).hexdigest())
            and doc.get("fetch_status") == "success"
            and doc.get("content_status") in {"readable", "support_document"}
            and doc.get("review_status") == doc.get("usage_status") == "approved"
            and rights.get("research_use") == rights.get("local_retention") == "approved")


def _time_ok(value, precision=None):
    try:
        if precision == "date":
            return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)) and datetime.fromisoformat(value) is not None
        return datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is not None
    except (TypeError, ValueError, AttributeError):
        return False


def question_issues(dev, holdout, merchants):
    issues = []
    aliases = [normalized_text(alias).casefold() for m in merchants
               for alias in [m.get("name"), *m.get("aliases", [])] if alias]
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
        text = normalized_text(q.get("text", "")).casefold()
        if not text.strip():
            issues.append(("question_empty", q.get("question_id")))
        if "http://" in text or "https://" in text or any(a in text for a in aliases):
            issues.append(("question_target_leak", q.get("question_id")))
        if any(key in q for key in ("gold", "gold_answer", "answer")):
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
    fact_map = {f["fact_id"]: f for f in facts if _approved_fact(f)}
    core = {m["merchant_id"] for m in merchants if m.get("selected") is True}
    by_question = {row["question_id"]: row for row in rows if row.get("question_id")}
    for q in questions:
        row = by_question.get(q["question_id"], {})
        candidates = row.get("candidates", []) if row.get("review_status") == "approved" else []
        other = core - {q.get("target_merchant_id")}
        supported_brands = set()
        satisfying, hard = set(), set()
        for c in candidates:
            p = product_map.get(c.get("product_id"), {})
            evidence = [fact_map.get(fid) for fid in c.get("evidence_ids", [])]
            evidence_ok = bool(p and evidence) and all(f and f.get("product_id") == c.get("product_id") for f in evidence)
            # Coverage is an independently reviewed assertion, never inferred from brand names.
            if c.get("status") == "satisfies" and evidence_ok and c.get("review_status") == "approved":
                supported_brands.add(p.get("merchant_id"))
                satisfying.add(c["product_id"])
            if c.get("role") == "hard_distractor" and c.get("status") in {"partial", "does_not_satisfy"} and evidence_ok and c.get("review_status") == "approved":
                hard.add(c["product_id"])
        if len(other) != 2 or not other <= supported_brands or not (hard - satisfying):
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
            if not _nonempty(rid) or rid in seen:
                errors.append(("missing_or_duplicate_id", f"{table}:{rid}"))
                continue
            if row.get("origin") == "synthetic":
                blockers.append(("synthetic_record", f"{table}:{rid}"))
            seen.add(rid)
    if errors:
        return {"structurally_valid": False, "research_ready": False, "errors": errors,
                "blockers": [], "warnings": [], "counts": {name: len(tables[name]) for name in TABLES}}
    merchants = {m["merchant_id"]: m for m in tables["merchants"] if m.get("merchant_id")}
    products = {p["product_id"]: p for p in tables["products"] if p.get("product_id")}
    docs = {d["document_id"]: d for d in tables["documents"] if d.get("document_id")}
    roots = {p["provenance_id"]: p for p in tables["provenance"] if p.get("provenance_id")}
    core = {mid for mid, m in merchants.items() if m.get("selected") is True}
    eligible = {did for did, doc in docs.items() if approved_page(doc)}
    keys = set()
    for p in products.values():
        if p.get("merchant_id") not in merchants or not p.get("model") or not p.get("region"):
            errors.append(("product_identity", p["product_id"]))
        if product_key(p) in keys:
            errors.append(("duplicate_product_identity", p["product_id"]))
        if p.get("identity_status") not in {"approved", "verified"}:
            blockers.append(("product_identity_pending", p["product_id"]))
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
        if d.get("content_scope") != "full_text" or not _nonempty(d.get("text")):
            blockers.append(("full_corpus_unavailable", d["document_id"]))
        else:
            if text_hash(d["text"]) != d.get("normalized_text_hash"):
                errors.append(("full_text_hash_mismatch", d["document_id"]))
            if d.get("full_text_hash") and d["full_text_hash"] != hashlib.sha256(d["text"].encode()).hexdigest():
                errors.append(("raw_text_hash_mismatch", d["document_id"]))
        if d.get("role") in {"target", "background"} and d["document_id"] not in eligible:
            blockers.append(("corpus_page_unapproved", d["document_id"]))
        if d.get("role") == "target" and d.get("merchant_id") not in core:
            blockers.append(("target_outside_core", d["document_id"]))
        if d.get("source_root_id") not in roots:
            errors.append(("document_source_root", d["document_id"]))
        rights = d.get("rights", {})
        if rights.get("research_use") != "approved":
            blockers.append(("research_rights_pending", d["document_id"]))
        if rights.get("local_retention") != "approved":
            blockers.append(("local_retention_pending", d["document_id"]))
        if d.get("role") == "target" and rights.get("adaptation") != "approved":
            blockers.append(("adaptation_rights_pending", d["document_id"]))
        if d.get("usage_status") == "approved" and rights.get("research_use") != "approved":
            errors.append(("rights_false_approval", d["document_id"]))
        if d.get("fetch_status") != "success":
            blockers.append(("document_not_fetched", d["document_id"]))
        if d.get("content_status") not in {"readable", "support_document"}:
            blockers.append(("document_not_readable", d["document_id"]))
        if d.get("text") is not None and page_status(d["text"], p.get("model") if p else None, d.get("page_type", "product")).startswith("failed"):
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
        if d.get("content_scope") in {"short_excerpt", "full_text"}:
            span = f.get("evidence_span")
            short = d["content_scope"] == "short_excerpt"
            excerpt = d.get("excerpt" if short else "text") or ""
            if isinstance(span, dict):
                start, end = span.get("start"), span.get("end")
                span_ok = (type(start) is int and type(end) is int and 0 <= start < end <= len(excerpt)
                           and excerpt[start:end] == span.get("quote") and span.get("scope") == d["content_scope"])
            else:
                span_ok = isinstance(span, str) and bool(span) and span in excerpt
            if not span_ok:
                errors.append(("evidence_excerpt_mismatch" if short else "evidence_full_text_mismatch", fid))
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
        if f.get("verification_status") == "verified" and (not evidence_ok or not _nonempty(f.get("reviewer_id"))):
            errors.append(("unreviewed_verified_fact", fid))
        if f.get("usage_status") == "approved" and d.get("rights", {}).get("research_use") != "approved":
            errors.append(("fact_rights_false_approval", fid))
        if not _approved_fact(f):
            blockers.append(("fact_review_pending", fid))
    conflicts = conflicting_fact_ids(tables["facts"])
    for f in tables["facts"]:
        if f.get("fact_id") in conflicts:
            blockers.append(("fact_conflict", f["fact_id"]))
            if f.get("conflict_status") != "conflict":
                errors.append(("unmarked_fact_conflict", f["fact_id"]))
    queries = tables["queries_dev"]
    facts = {f["fact_id"]: f for f in tables["facts"]}
    usable_facts = {fid: f for fid, f in facts.items() if f.get("document_id") in eligible
                    and _approved_fact(f) and fid not in conflicts}
    if not queries:
        blockers.append(("dev_questions_missing", "independent development questions required"))
    for q in queries:
        if q.get("split") != "dev":
            errors.append(("query_split", q.get("question_id")))
        if q.get("review_status") != "approved":
            blockers.append(("dev_review_pending", q.get("question_id")))
    for q in holdout:
        if q.get("split") != "holdout":
            errors.append(("query_split", q.get("question_id")))
        if q.get("origin") == "synthetic":
            blockers.append(("synthetic_record", q.get("question_id")))
        if docs.get(q.get("target_document_id"), {}).get("role") != "target":
            errors.append(("holdout_target_role", q.get("question_id")))
    for q in queries + holdout:
        if q.get("target_document_id") not in docs or q.get("target_merchant_id") not in merchants:
            errors.append(("query_target_missing", q.get("question_id")))
        elif docs[q["target_document_id"]].get("merchant_id") != q.get("target_merchant_id"):
            errors.append(("query_target_binding", q.get("question_id")))
        constraints = q.get("constraints")
        if (not all(_nonempty(q.get(key)) for key in ("question_id", "query_family_id", "intent", "text"))
                or not isinstance(constraints, list) or not all(isinstance(c, dict) for c in constraints)):
            errors.append(("query_schema", q.get("question_id")))
        ids = q.get("expected_evidence_ids")
        if not isinstance(ids, list) or not ids or any(not _nonempty(fid) or fid not in facts for fid in ids):
            errors.append(("query_evidence_missing", q.get("question_id")))
        elif any(facts[fid].get("document_id") != q.get("target_document_id") for fid in ids):
            errors.append(("query_evidence_binding", q.get("question_id")))
        elif q.get("review_status") == "approved" and any(fid not in usable_facts for fid in ids):
            blockers.append(("query_evidence_unapproved", q.get("question_id")))
    if not any(code == "query_schema" for code, _ in errors):
        errors.extend(question_issues(queries, holdout, list(merchants.values())))
        blockers.extend(competition_issues(tables["competition"], queries + holdout,
                        list(products.values()), list(usable_facts.values()), list(merchants.values())))
    allocation = Counter(q.get("target_merchant_id") for q in holdout)
    if len(holdout) != 30 or allocation != {mid: 10 for mid in core} or any(q.get("review_status") != "approved" for q in holdout):
        blockers.append(("holdout_unsealed", "independent evaluator required"))
    if len(core) != 3:
        blockers.append(("merchant_selection_incomplete", "three core merchants required"))
    target_texts = {docs[did]["normalized_text_hash"] for did in eligible if docs[did]["role"] == "target"}
    background_texts = {docs[did]["normalized_text_hash"] for did in eligible if docs[did]["role"] == "background"}
    targets, background = len(target_texts), len(background_texts - target_texts)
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
            "approved_counts": {"selected_merchants": len(core), "target": targets, "background": background,
                                "facts": len(usable_facts), "dev": sum(q.get("review_status") == "approved" for q in queries)},
            "conflicting_fact_ids": conflicts, "duplicate_content_groups": dupes,
            "attribute_coverage": dict(sorted(Counter(f["attribute"] for f in tables["facts"]).items()))}


def seal_holdout(questions, tables, reviewer_id):
    if not _nonempty(reviewer_id) or any(q.get("split") != "holdout" or q.get("review_status") != "approved" for q in questions):
        raise ValueError("independent reviewed holdout required")
    if len(questions) != 30 or len({q.get("question_id") for q in questions}) != 30:
        raise ValueError("exactly thirty unique holdout questions required")
    expected = {m["merchant_id"] for m in tables["merchants"] if m.get("selected") is True}
    allocation = Counter(q.get("target_merchant_id") for q in questions)
    if set(allocation) != expected or any(n != 10 for n in allocation.values()):
        raise ValueError("ten questions per core merchant required")
    report = validate_dataset(tables, questions)
    if not report["research_ready"]:
        raise ValueError("unresolved dataset, rights, evidence, review or competition checks")
    payload = sorted(questions, key=lambda q: q["question_id"])
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    return {"status": "sealed", "count": 30, "sha256": digest, "reviewer_id": reviewer_id,
            "independence": "reviewer_attested_not_automatically_proven"}
