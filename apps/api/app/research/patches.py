"""One-atom diagnosis and reversible, reviewed edits to *visible text copies*.

This first strategy admits only verbatim, self-contained quantitative evidence.
The site/KB/retrieval/context observations are supplied by the audit, never
estimated from BM25 rank. It neither reads a holdout nor writes a website.
"""

import hashlib
import re
from datetime import date
from urllib.parse import urlsplit

from .dataset import approved_page, canonical_url, normalized_text, text_hash
from .manifest import canonical_hash


def _raw(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _required(ok, reason):
    if not ok:
        raise ValueError(reason)


def _label(value):
    return isinstance(value, str) and bool(value.strip())


_SENTENCE = re.compile(r"[。！？\r\n]+")
_QUALIFIER = re.compile(
    r"作废|失效|撤回|撤销|废止|过期|下架|停用|暂停|停供|停售|停止|取消|更正|变更|维修|"
    r"暂不|不再|不接受|不适用|不保证|不能保证|不可用|不提供|未提供|尚未|未生效|待核实|待确认|"
    r"仅限|仅供|仅适用|仅在|除外|示例|旧版|旧公告|历史数据|上周数据|改为|以.{1,20}为准|需(?:提前)?预约"
)
_QUANTITY = r"(?:\d{1,12}(?:\.\d{1,6})?|[零〇一二两三四五六七八九十百千万]{1,12})"
_ALIASES = (
    ("儿童餐椅", "宝宝餐椅", "婴儿餐椅", "儿童椅", "宝宝椅", "高脚椅", "高椅", "餐椅", "儿童座椅", "高脚凳"),
    ("停车位", "泊车位", "车位", "泊位"),
    ("重量", "净重", "机身重", "克重", "单重"),
)


def _disjoint_days(condition, sentence):
    """Only discard unmistakably disjoint weekday/weekend scopes."""
    weekend = r"周末|双休日|(?:周|星期|礼拜)[六日天]"
    weekday = r"工作日|(?:周|星期)一[至到~-](?:周|星期)?五"
    for wanted, other in ((weekend, weekday), (weekday, weekend)):
        if (re.fullmatch(wanted, condition) and re.search(other, sentence)
                and not re.search(wanted + "|每日|每天|天天|全周|节假日|除|非|不论|无论|不限|之外", sentence)):
            return True
    return False


def _possible_quantity(text, atom):
    """Block a possible paraphrase even when its number agrees. Never infer a replacement."""
    if type(atom["normalized_value"]) is not int:
        return False
    attribute = atom["attribute"]
    subject = re.sub(r"(?:总数量|数量|总数|数目|个数|把数|台数)$", "", attribute) or attribute
    names = {subject}
    for aliases in _ALIASES:
        if any(name in subject for name in aliases):
            names.update(aliases)
    name = "(?:" + "|".join(map(re.escape, sorted(names))) + ")"
    measure = re.compile(_QUANTITY + r"(?:把|张|套|只|台|个|位|件|辆|组|公斤|千克|克|kg|g|毫米|厘米|mm|cm)")
    adjacent = re.compile(name + r"(?:共计|共有|数量|总数|约|共|有|为|:|x|×){0,3}" + _QUANTITY)
    sentences = _SENTENCE.split(text)
    for index, raw in enumerate(sentences):
        sentence = "".join(normalized_text(raw).lower().split())
        if not any(n in sentence for n in names) or _disjoint_days(atom["condition"], sentence):
            continue
        if (measure.search(sentence) or adjacent.search(sentence) or _QUALIFIER.search(sentence)
                or re.search(r"没有|无此|不设|已无|借完|用尽|用完|数量有限", sentence)):
            return True
        if index + 1 < len(sentences):
            following = sentences[index + 1].strip()
            if re.match(r"^(?:上述|该项|此项|本项|该服务|服务|目前|现已|现仅|仅剩|共|数量|因维修|注意)", following) and (
                    _QUALIFIER.search(following) or measure.search(following)):
                return True
    return False


def _qualified_context(text, start, end, atom):
    # An exact sentence may still be an obsolete notice or a conditional example.
    left = _SENTENCE.split(text[:start].rstrip("。！？\r\n "))[-1]
    right = _SENTENCE.split(text[end:].lstrip("。！？\r\n "), maxsplit=1)[0]
    return any(_QUALIFIER.search("".join(normalized_text(s).split())) or _possible_quantity(s, atom)
               for s in (left, right))


def _verify_page(page, case, synthetic):
    _required(page["role"] == "target" and page["document_id"] == case["document_id"], "wrong page")
    _required(page["normalized_text_hash"] == case["parent_hash"] == text_hash(page["text"])
              and case["raw_parent_hash"] == _raw(page["text"]), "parent hash drift")
    _required(canonical_url(page["source_url"]) == page["canonical_url"], "canonical URL mismatch")
    if synthetic:
        _required(page.get("origin") == case.get("origin") == "synthetic"
                  and (urlsplit(page["canonical_url"]).hostname or "").endswith(".test"),
                  "expected synthetic page and case")
    else:
        _required(approved_page(page) and page["rights"].get("adaptation") == "approved",
                  "page use or adaptation not approved")
        _required(case.get("origin") != "synthetic" and case.get("review_status") == "approved"
                  and _label(case.get("reviewer_id")), "reviewed case required")


def _unsupported(page, case, evidence, synthetic):
    """A failed match is not permission to write a different or partial fact."""
    entity = page.get("product_id") or (page["document_id"] if synthetic else None)
    if (not entity or not page.get("merchant_id")
            or not all(row.get("merchant_id") == page["merchant_id"] and row.get("product_id") == entity
                       for row in (case, evidence))):
        return "entity_mismatch"
    if synthetic:
        if evidence.get("origin") != "synthetic":
            return "unreviewed_evidence"
    else:
        rights = evidence.get("rights", {})
        if (evidence.get("origin") == "synthetic" or evidence.get("verification_status") != "verified"
                or not _label(evidence.get("reviewer_id")) or evidence.get("usage_status") != "approved"
                or any(rights.get(key) != "approved" for key in ("research_use", "local_retention", "adaptation"))):
            return "unreviewed_evidence"
    if (evidence.get("party") != "first_party" or not _label(evidence.get("source_root_id"))
            or not _label(evidence.get("fact_id")) or evidence.get("relation") != "supports"
            or evidence.get("conflict_status") != "clear"):
        return "uncertain_provenance_or_support"
    try:
        url = canonical_url(evidence["source_url"])
        if urlsplit(url).hostname != urlsplit(page["canonical_url"]).hostname:
            return "source_host_mismatch"
        if not (date.fromisoformat(evidence["valid_from"]) <= date.fromisoformat(case["as_of"])
                <= date.fromisoformat(evidence["valid_until"])):
            return "stale_evidence"
    except (KeyError, TypeError, ValueError):
        return "uncertain_time_or_source"
    atom = case["atom"]
    expected = {"attribute", "operator", "normalized_value", "unit", "condition", "negated"}
    if (set(atom) != expected or atom["negated"] is not False or atom["operator"] != "eq"
            or not _label(atom["attribute"]) or not _label(atom["condition"])
            or atom["condition"] in ("未知", "不确定", "unknown")
            or canonical_hash(evidence.get("atom")) != canonical_hash(atom)):
        return "unsupported_or_mismatched_atom"
    text = evidence["source_text"]
    span = evidence["evidence_span"]
    start, end, quote = span["start"], span["end"], span["quote"]
    if (text_hash(text) != evidence["source_hash"] or not _label(quote)
            or type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text)
            or text[start:end] != quote or (start and text[start - 1] not in "。！？\n")
            or not re.fullmatch(r"[^<>。！？\r\n]{1,120}。", quote)):
        return "invalid_span"
    if any(value not in quote for value in (atom["attribute"], atom["condition"], str(atom["normalized_value"]))):
        return "unbound_claim"
    if re.search(r"不含|不支持|未提供|不提供|不超过|不少于|最多|最少|仅限|大约|约为", quote):
        return "uncertain_bound_or_negation"
    value, unit = atom["normalized_value"], atom["unit"]
    if type(value) is int:
        if (value <= 0 or unit not in ("把", "个", "位", "台", "克", "g", "mm")
                or not re.fullmatch(r"[\u4e00-\u9fff]{1,16}", atom["attribute"])
                or not re.fullmatch(r"[\u4e00-\u9fff]{1,16}", atom["condition"])
                or quote != f"{atom['condition']}{atom['attribute']}为{value}{unit}。"):
            return "unsupported_quantity_or_wording"
    elif not _label(value) or unit is not None:
        return "unsupported_value_or_unit"
    if _QUALIFIER.search(quote) or _qualified_context(text, start, end, atom):
        return "qualified_evidence_context"
    return None


def _patch(page, case, evidence):
    text = page["text"]
    anchor = case["anchor"]
    old, block_id = anchor["text"], anchor["block_id"]
    _required(_label(block_id) and _label(old) and text.find(old) >= 0
              and text.find(old) == text.rfind(old), "missing or ambiguous block")
    start = text.index(old)
    _required((start == 0 or text[start - 1] in "。！？\n") and old.endswith("。")
              and old.count("。") == 1, "single complete sentence required")
    quote = evidence["evidence_span"]["quote"]
    block = old + quote
    candidate = text[:start] + block + text[start + len(old):]
    protected = case["protected_claims"]
    _required(isinstance(protected, list) and all(_label(p) and 0 < text.count(p) == candidate.count(p)
                                                 for p in protected), "protected text lost or duplicated")
    _required(candidate.count(block) == 1 and candidate.count(quote) == 1, "duplicate patch content")
    inverse = {
        "document_id": page["document_id"], "block_id": block_id, "start": start,
        "before": block, "after": old, "raw_parent_hash": _raw(candidate), "raw_result_hash": _raw(text),
    }
    _required(rollback(candidate, inverse) == text, "inverse mismatch")
    # Pure insertion of normalized characters, so the exact edit distance is
    # the normalized length delta. No evaluator labels are consulted.
    length = len(normalized_text(candidate))
    return {
        "op": "replace_text", "block_id": block_id, "start": start, "old_hash": _raw(old),
        "before": old, "after": block, "result_hash": text_hash(candidate),
        "atomic_claim_ids": [evidence["fact_id"]], "protected_claims": list(protected),
        "evidence_span": dict(evidence["evidence_span"]), "source_hash": evidence["source_hash"],
        "source_url": evidence["source_url"], "source_root_id": evidence["source_root_id"],
        "edit_ratio": (length - len(normalized_text(text))) / length, "inverse_patch": inverse,
        "risk": "quantitative_fact_requires_review",
    }


def rollback(candidate, inverse):
    """Reject a changed candidate, a second rollback or any displaced anchor."""
    _required(_raw(candidate) == inverse["raw_parent_hash"], "rollback parent drift")
    start, block = inverse["start"], inverse["before"]
    _required(type(start) is int and start >= 0 and candidate.startswith(block, start)
              and candidate.count(block) == 1, "rollback anchor mismatch")
    restored = candidate[:start] + inverse["after"] + candidate[start + len(block):]
    _required(_raw(restored) == inverse["raw_result_hash"], "rollback result drift")
    return restored


def _decide(page, case, synthetic):
    evidence = case.get("evidence")
    if not evidence:
        return "collect", "missing_evidence", None
    reason = _unsupported(page, case, evidence, synthetic)
    if reason:
        return "abstain", reason, None
    layers = case["layers"]
    if layers.get("site") not in ("present", "missing"):
        return "collect", "site_unknown", None
    atom = case["atom"]
    quote = evidence["evidence_span"]["quote"]
    if layers["site"] == "present":
        existing = re.search(r"(?:^|[。！？\n])\s*" + re.escape(quote), page["text"])
        if not existing:
            return "abstain", "site_evidence_mismatch", None
        if _qualified_context(page["text"], existing.start(), existing.end(), atom):
            return "abstain", "qualified_evidence_context", None
    elif (normalized_text(atom["attribute"]) in normalized_text(page["text"])
            or _possible_quantity(page["text"], atom)
            or canonical_url(evidence["source_url"]) == page["canonical_url"]
            or evidence["source_root_id"] == page.get("source_root_id")):
        return "abstain", "possible_existing_claim", None
    for key, failure in (("kb", "extraction_gap"), ("retrieval", "retrieval_gap"),
                         ("context", "context_gap")):
        if type(layers.get(key)) is not bool:
            return "collect", "unobserved_layer", None
        if not layers[key]:
            return "internal_fix", failure, None
    if layers["site"] == "present":
        return "noop", "already_supported", None
    if type(atom["normalized_value"]) is not int:
        return "abstain", "unsupported_completion_strategy", None
    return "edit", "verified_fact_missing", _patch(page, case, evidence)


def propose(page, case, *, synthetic=False):
    """Produce a read-only proposal. No candidate may leave this gate without review."""
    _verify_page(page, case, synthetic)
    action, reason, patch = _decide(page, case, synthetic)
    body = {
        "synthetic": synthetic, "document_id": page["document_id"], "action": action,
        "reason": reason, "parent_hash": case["parent_hash"], "raw_parent_hash": case["raw_parent_hash"],
        "case_hash": canonical_hash(case), "page_hash": canonical_hash(page),
        "patch": patch, "review_status": "pending",
    }
    return {**body, "proposal_id": canonical_hash(body)}


def apply_review(page, case, proposal, review, *, synthetic=False):
    """Bind a separate, proposal-specific decision to the exact checked inputs."""
    _required(canonical_hash(proposal) == canonical_hash(propose(page, case, synthetic=synthetic)),
              "proposal changed")
    _required(review.get("proposal_id") == proposal["proposal_id"], "review binding mismatch")
    status = review.get("status")
    if synthetic:
        _required(status in ("synthetic_accept", "synthetic_reject"), "fixture decision required")
    else:
        _required(status in ("approved", "rejected") and _label(review.get("reviewer_id"))
                  and review.get("origin") != "synthetic", "human decision required")
    action = "rejected" if status in ("rejected", "synthetic_reject") else proposal["action"]
    before = after = page["text"]
    if action == "edit":
        patch = proposal["patch"]
        start = patch["start"]
        after = before[:start] + patch["after"] + before[start + len(patch["before"]):]
        _required(text_hash(after) == patch["result_hash"] and rollback(after, patch["inverse_patch"]) == before,
                  "failed forward/inverse check")
    variant = {
        "origin": "synthetic" if synthetic else "reviewed_copy",
        "document_id": page["document_id"], "arm": "D", "parent_hash": text_hash(before),
        "text": after, "normalized_text_hash": text_hash(after), "review_status": status,
        "reviewer_id": review.get("reviewer_id"), "proposal_id": proposal["proposal_id"],
    }
    # Leave gold judgments visibly incomplete. T08 rejects a pending record.
    repair = {
        "target_document_id": page["document_id"], "arm": "D", "action": action,
        "before": before, "after": after, "changed_blocks": int(before != after), "schema_changes": 0,
        "claims": ([{"claim_id": case["evidence"]["fact_id"], "support": None}] if action == "edit" else []),
        "wrong_entity": None, "wrong_action": None, "protected_damage": None, "effective": None,
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost_cny": 0, "latency_ms": None},
        "synthetic": synthetic, "proposal_id": proposal["proposal_id"],
    }
    return variant, repair
