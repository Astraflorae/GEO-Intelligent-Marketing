"""Page-level triage only. Never reads permission proofs, snapshots or holdout files."""
from collections import Counter
from datetime import UTC, datetime

from . import intake as gate
from .evaluation_io import read_json, read_jsonl

VERSION = "rights-preflight-1"
# Only this reviewed public inventory may appear on the standalone team worksheet.
PUBLIC_SCOPE = "2cb3cb49cc994bc927b8d5100fad979044f4190070c0a0f1262be86fd0c41eb3"


def _rights(page):
    rights = page.get("rights") or {}
    for key, label in (("research_use", "研究用途"), ("local_retention", "全文留存")):
        if rights.get(key) != "approved":
            yield label + "未确认"
    if page.get("role") == "target" and rights.get("adaptation") != "approved":
        yield "目标页改编未确认"
    if rights.get("redistribution") not in ("approved", "not_authorized"):
        yield "再分发范围未确定"


def candidates():
    tables = gate._tables(gate.DEFAULT)
    config = read_json(gate.CONFIG)
    gate._check(gate.scope(tables, config) == PUBLIC_SCOPE, "candidate_inventory_changed")
    merchants = gate._index(tables["merchants"], "merchant_id")
    products = gate._index(tables["products"], "product_id")
    pages = []
    represented = set()
    for n, doc in enumerate(tables["documents"], 1):
        product = products[doc["product_id"]]
        facts = [f for f in tables["facts"] if f["document_id"] == doc["document_id"]]
        represented.add(doc["merchant_id"])
        variant = product["variant"]
        unresolved = "unresolved" in variant
        label = {"standard": "标准版", "unspecified": "未注明版本"}.get(variant, variant)
        pages.append(dict(row=n, merchant=merchants[doc["merchant_id"]]["name"], model=product["model"],
                          variant="待核实" if unresolved else label, url=doc["source_url"],
                          observed=doc["observed_at"], facts=len(facts),
                          pending_facts=sum(f["verification_status"] != "verified" for f in facts),
                          missing_sku=not product.get("sku"), unresolved_variant=unresolved,
                          notes=doc.get("notes", []), issues=[*_rights(doc), "未分配页面角色",
                                                           "仅有摘录", "用于目标页前需核实改编许可"]))
    return dict(version=VERSION, scope_hash=PUBLIC_SCOPE, goals=gate._goals(config), pages=pages,
                without_pages=[m["name"] for k, m in merchants.items() if k not in represented],
                generation_allowed=False)


def _page_errors(doc, root, merchant, ledger, binding, now):
    if ("text" in doc or doc.get("content_scope") != "full_text" or doc.get("origin") != "observed"
            or doc.get("review_status") != "approved" or doc.get("usage_status") != "approved"
            or not gate._text(doc.get("capture_method")) or doc.get("capture_method") != root.get("capture_method")):
        yield "metadata_or_source_missing"
    yield from gate._check_page(doc, root, merchant)
    yield from _rights(doc)
    if not ledger:
        yield "missing_permission_row"
        return
    try:
        gate._check_grant(doc, ledger, binding, now)
    except gate.IntakeError as exc:
        yield str(exc)
    except (ValueError, KeyError, TypeError, OverflowError):
        yield "invalid_permission_fields"
    if not gate._valid_digest(ledger.get("proof_hash")):
        yield "missing_proof_digest"


def preflight(folder, config_path=gate.CONFIG):
    """Use only row positions and fixed reason codes in terminal output."""
    folder = gate._private(folder)
    tables = gate._tables(folder)
    config = read_json(config_path)
    gate._goals(config)
    now = datetime.now(UTC)
    docs = gate._index(tables["documents"], "document_id")
    merchants = gate._index(tables["merchants"], "merchant_id")
    products = gate._index(tables["products"], "product_id")
    roots = gate._index(tables["provenance"], "provenance_id")
    try:
        ledger = read_jsonl(gate._member(folder, "permissions.jsonl"))
    except FileNotFoundError:
        ledger = []
    grants = gate._index(ledger, "document_id", "permission_coverage")
    binding = gate.scope(tables, config)
    issues = []
    if not docs:
        issues.append("empty_inventory")
    if set(grants) - set(docs):
        issues.append("unmatched_permission_rows")
    if any(r.get("origin") == "synthetic" for rows in tables.values() for r in rows):
        issues.append("synthetic_not_eligible")
    pages = []
    for pos, (key, doc) in enumerate(docs.items(), 1):
        root = roots.get(doc.get("source_root_id"), {})
        merchant = merchants.get(doc.get("merchant_id"), {})
        errors = list(_page_errors(doc, root, merchant, grants.get(key), binding, now))
        if not gate._product_matches(doc, products):
            errors.append("document_product_region")
        pages.append(dict(row=pos, issues=sorted(set(errors))))
    counts = Counter(code for page in pages for code in page["issues"])
    return dict(version=VERSION, stage="metadata_only", pages=pages, issues=issues,
                counts=dict(sorted(counts.items())), proof_files_checked=False, snapshots_checked=False,
                approved=False, generation_allowed=False, sealed=False)
