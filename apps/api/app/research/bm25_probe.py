"""Offline A/A and A/B/D retrieval probes. No answer generation or scoring."""

import secrets
from dataclasses import asdict, dataclass, replace
from urllib.parse import urlsplit

from . import dataset, manifest
from .bm25 import BM25Index, Config, Page


@dataclass
class Probe:
    summary: dict
    audit: list[dict]
    contexts: list[dict]


def _originals(documents, synthetic):
    pages = {}
    for row in documents:
        if synthetic:
            if (row.get("origin") != "synthetic"
                    or not (urlsplit(row["canonical_url"]).hostname or "").endswith(".test")
                    or row.get("role") not in {"target", "background"}):
                raise ValueError("synthetic probe requires fictional .test pages")
        else:
            if row.get("origin") == "synthetic" or not dataset.approved_page(row):
                raise ValueError("unapproved or incomplete source page")
            if row["role"] == "target" and row["rights"].get("adaptation") != "approved":
                raise ValueError("target adaptation not approved")
        page = Page(row["document_id"], row["canonical_url"], row["text"])
        if dataset.canonical_url(row["source_url"]) != page.canonical_url:
            raise ValueError("canonical URL mismatch")
        if page.document_id in pages or row["normalized_text_hash"] != page.version_hash:
            raise ValueError("duplicate document or mismatched content hash")
        pages[page.document_id] = page
    return pages


def _variants(rows, originals, targets, synthetic):
    expected = {(target, arm) for target in targets for arm in ("B", "D")}
    variants = {}
    for row in rows:
        key = (row["document_id"], row["arm"])
        if key not in expected or key in variants:
            raise ValueError("unknown, extra or repeated page variant")
        if synthetic:
            if row.get("origin") != "synthetic":
                raise ValueError("synthetic variants required")
        elif (row.get("origin") == "synthetic" or row.get("review_status") != "approved"
              or not (row.get("reviewer_id") or "").strip()):
            raise ValueError("variant review required")
        base = originals[row["document_id"]]
        if row["parent_hash"] != base.version_hash:
            raise ValueError("variant does not bind to the original page")
        # Even a no-op is explicit. No missing B/D arm can silently become A.
        variant = replace(base, text=row["text"])
        if row["normalized_text_hash"] != variant.version_hash:
            raise ValueError("variant text hash mismatch")
        variants[key] = variant
    if set(variants) != expected:
        raise ValueError("missing B or D variant")
    return variants


def _background(index, target):
    return manifest.canonical_hash([p.identity() for p in index.pages if p.document_id != target])


def _trace(index, hits, question, arm, synthetic):
    pages = {p.document_id: p for p in index.pages}
    target = question["target_document_id"]
    query = dataset.retrieval_input(question)
    # The fixture key is reproducible and public. Real dev probes use fresh
    # opaque IDs, resolved solely via the separate evaluator ledger.
    probe_id = (manifest.canonical_hash(["fixture", query["question_id"], arm])[:32]
                if synthetic else secrets.token_hex(16))
    candidates = [asdict(hit) for hit in hits]
    ranked = candidates[:index.config.page_k]
    context_map = []
    sources = []
    for hit in ranked[:index.config.context_pages]:
        citation_id = f"S{hit['rank']}"
        text = pages[hit["document_id"]].text[hit["start"]:hit["end"]]
        context_map.append({**hit, "citation_id": citation_id})
        sources.append({"citation_id": citation_id, "text": text})
    context = {"probe_id": probe_id, "question": query["text"], "sources": sources}
    trace = {
        "probe_id": probe_id, "question_id": query["question_id"], "arm": arm,
        "target_merchant_id": question["target_merchant_id"], "target_document_id": target,
        "target_version_hash": pages[target].version_hash,
        "target_rank": next((h["rank"] for h in ranked[:10] if h["document_id"] == target), None),
        "index_hash": index.index_hash, "background_hash": _background(index, target),
        "input_hash": manifest.canonical_hash([query, index.index_hash]),
        "context_hash": manifest.canonical_hash([query["text"], sources]),
        "candidates": candidates, "pages": ranked, "context_map": context_map,
        "synthetic": synthetic,
    }
    return trace, context


def run_probe(documents, queries, variants, retrieval, *, synthetic=False):
    """Probe only dev inputs. The evaluator selects the page, never a search hit."""
    config = Config(**retrieval)
    originals = _originals(documents, synthetic)
    owners = {d["document_id"]: d["merchant_id"] for d in documents if d["role"] == "target"}
    if not queries or len({q["question_id"] for q in queries}) != len(queries):
        raise ValueError("non-empty queries with unique IDs required")
    for q in queries:
        if not q["question_id"].strip() or not q["text"].strip() or q.get("split") != "dev":
            raise ValueError("non-empty development questions only")
        if not q.get("target_merchant_id") or owners.get(q["target_document_id"]) != q["target_merchant_id"]:
            raise ValueError("invalid question target binding")
        if synthetic and q.get("origin") != "synthetic":
            raise ValueError("synthetic questions required")
        if not synthetic and (q.get("origin") == "synthetic" or q.get("review_status") != "approved"):
            raise ValueError("unapproved development query")

    targets = {q["target_document_id"] for q in queries}
    edits = _variants(variants, originals, targets, synthetic)
    base = BM25Index(originals.values(), config)
    control = BM25Index(reversed(base.pages), config)
    audit, contexts = [], []
    for q in sorted(queries, key=lambda row: row["question_id"]):
        target = q["target_document_id"]
        text = dataset.retrieval_input(q)["text"]
        baseline_hits = base.search(text)
        if control.index_hash != base.index_hash or control.search(text) != baseline_hits:
            raise ValueError("A/A mismatch, aborting probe")
        for arm in ("A", "B", "D"):
            if arm == "A":
                index, hits = base, baseline_hits
            else:
                # Single-key substitution followed by a full rebuild, never an
                # append or an overlay on the previous arm's index.
                edited = edits[(target, arm)]
                index = BM25Index({**originals, target: edited}.values(), config)
                if _background(index, target) != _background(base, target):
                    raise ValueError("background changed, aborting probe")
                hits = index.search(text)
            trace, context = _trace(index, hits, q, arm, synthetic)
            audit.append(trace)
            contexts.append(context)

    summary = {
        "scope": "synthetic_engineering" if synthetic else "approved_dev_probe",
        "retrieval": config.specification(), "original_index_hash": base.index_hash,
        "question_count": len(queries), "page_count": len(originals),
        "aa_matches": len(queries), "arm_units": len(audit), "actual_answer_count": 0,
        "trace_hash": manifest.canonical_hash([
            {k: v for k, v in row.items() if k != "probe_id"} for row in audit
        ]),
    }
    # Do not retain the arm ordering in the file intended for blind review.
    return Probe(summary, audit, sorted(contexts, key=lambda row: row["probe_id"]))
