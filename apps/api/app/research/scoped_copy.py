"""Conservative copy-review extensions. No retrieval, publication or model calls.

The T10 replay imports patches.py directly. Keep its historical quantity protocol
and inputs independent from the opt-in copy templates in this module.
"""

import re
from datetime import date, datetime
from posixpath import normpath
from urllib.parse import unquote, urlsplit

from . import patches
from .dataset import canonical_url, text_hash
from .manifest import canonical_hash


SCOPE = "copy_scope"
HOURS = "营业时段"
LINK = "连接方式"
_CLOCK = r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"
_NAME = re.compile(r"[\u4e00-\u9fff]{2,16}")
_CODE = re.compile(r"[A-Z][A-Z0-9]{0,7}(?:-[A-Z0-9]{1,8}){0,2}")
# Only short, affirmative descriptions of other topics are eligible for insertion.
# A new phrasing outside this grammar must return to a human, not be normalized.
_NEUTRAL = {
    "hours": re.compile(
        r"(?:设有|提供|备有|配有)(?:堂食服务|儿童餐椅|靠窗座位|户外座位|阅读区|无障碍坡道|纸质菜单|饮用水|婴儿车停放区)。"
    ),
    "mouse": re.compile(
        r"(?:采用|配备|设有|配有)(?:磨砂外壳|防滑侧裙|静音按键|对称设计|防滑滚轮|侧键|金属滚轮|指示灯)。"
    ),
}


def is_scoped(page, case):
    evidence = case.get("evidence") or {}
    return (any(SCOPE in row for row in (page, case, evidence))
            or case["atom"]["attribute"] in (HOURS, LINK))


def _subject(scope):
    """Match visible identity, not just metadata, including mouse edition and SKU."""
    if not isinstance(scope, dict) or any(not isinstance(v, str) for v in scope.values()):
        return None
    brand = scope.get("brand", "")
    if (not _NAME.fullmatch(brand) or scope.get("region") != "CN"
            or re.search(r"不支持|暂停|停用|仅限|无法|限定|旧版|样机|已关闭|未开", brand + scope.get("branch", ""))):
        return None
    if scope.get("kind") == "hours" and set(scope) == {"kind", "region", "brand", "branch"}:
        branch = scope["branch"]
        if (_NAME.fullmatch(branch) and branch.endswith("店")
                and not re.fullmatch(r"(?:本|该|其余|各|全部|所有|全市|其他|部分|多个|多家)?(?:门|分)?店", branch)):
            return f"{brand}（{branch}）"
    if (scope.get("kind") == "mouse" and set(scope) == {"kind", "region", "brand", "model", "variant", "sku"}
            and re.fullmatch(r"20[0-9]{2}版", scope["variant"])
            and all(_CODE.fullmatch(scope[k]) and re.search(r"[0-9]", scope[k]) for k in ("model", "sku"))):
        return f"{brand} {scope['model']} 无线鼠标（中国版，{scope['variant']}，货号 {scope['sku']}）"
    return None


def _statements(scope, subject, atom):
    """Return the only supported assertion and its neutral follow-up question."""
    condition, value = atom["condition"], atom["normalized_value"]
    if (not isinstance(value, str) or atom["unit"] is not None or atom["negated"] is not False
            or atom["operator"] != "eq"):
        return None
    if scope["kind"] == "hours":
        if (atom["attribute"] != HOURS or condition not in ("周末堂食", "工作日堂食")
                or not re.fullmatch(f"{_CLOCK}至{_CLOCK}", value) or value[:5] >= value[-5:]):
            return None
        stem = f"{subject}{condition}的营业时段"
        return f"{stem}为{value}。", f"{stem}是什么？"
    if atom["attribute"] != LINK:
        return None
    if re.fullmatch(r"蓝牙(?:4\.2|5\.[0-4])", value):
        if condition not in ("已启用蓝牙的 Windows 11 笔记本", "已启用蓝牙的 macOS 14 笔记本"):
            return None
    elif match := re.fullmatch(r"配套 (USB-[AC]) 2\.4GHz 接收器", value):
        if condition != f"带 {match[1]} 接口的 Windows 11 台式机":
            return None
    else:
        return None
    stem = f"{subject}在{condition}上支持的连接方式"
    return f"{stem}包括{value}。", f"{stem}有哪些？"


def _neutral_page(text, scope, subject, anchor):
    """All sentences must concern the same subject, with no unexamined qualifiers."""
    if not text.strip() or not anchor.startswith(subject):
        return False
    prefix = "本店" if scope["kind"] == "hours" else "本款鼠标"
    chunks = text.strip().removesuffix("。").split("。")
    if not text.strip().endswith("。"):
        return False
    for sentence in chunks:
        sentence = sentence.strip()
        start = next((p for p in (subject, prefix) if sentence.startswith(p)), None)
        if not start or not _NEUTRAL[scope["kind"]].fullmatch(sentence[len(start):] + "。"):
            return False
    return True


def _current(row, day):
    """Never discard contradictory dates/status flags supplied alongside the required record."""
    if (row.get("freshness_status", "fresh") != "fresh"
            or row.get("review_status", "approved") not in ("approved", "confirmed")
            or row.get("usage_status", "approved") != "approved"
            or row.get("verification_status", "verified") != "verified"
            or row.get("conflict_status", "clear") != "clear" or row.get("conflict_group_id")
            or row.get("trust_status") in ("conflict", "rejected", "expired")):
        return False
    try:
        for data in (row, row.get("rights", {})):
            if not isinstance(data, dict):
                return False
            if not (date.fromisoformat(data.get("valid_from", day.isoformat())) <= day
                    <= date.fromisoformat(data.get("valid_until", day.isoformat()))):
                return False
            for key in ("observed_at", "reviewed_at"):
                if key in data and datetime.fromisoformat(data[key]).date() > day:
                    return False
    except (TypeError, ValueError):
        return False
    return True


def _linked_identity(page, case, evidence):
    """An explicit branch/edition identifier cannot contradict the visible name."""
    for keys in (("branch_id", "store_id"), ("entity_key",), ("variant_id",), ("sku_id",)):
        ids = [r[key] for r in (page, case, evidence) for key in keys if key in r]
        if ids and (not all(patches._label(v) and v == v.strip() for v in ids)
                    or len(set(ids)) != 1 or not all(any(k in row for k in keys) for row in (page, evidence))):
            return False
    return True


def _source_path(url):
    # Tolerate benign spelling differences only for detecting an alias, never to prove provenance.
    parts = urlsplit(canonical_url(url))
    path = normpath("/" + unquote(parts.path).replace("\\", "/").lstrip("/")).casefold()
    return path.removesuffix("/index.html").removesuffix("/index.htm") or "/"


def _decide(page, case, question, synthetic, review_day):
    evidence = case.get("evidence")
    if not evidence:
        return "collect", "missing_evidence", None
    reason = patches._unsupported(page, case, evidence, synthetic)
    if reason:
        return "abstain", reason, None
    if not synthetic:
        patches._required(case["as_of"] == review_day.isoformat() and evidence.get("origin"),
                          "current review and provenance required")
    rows = (page, case, evidence)
    day = date.fromisoformat(case["as_of"])
    if not all(_current(row, day) for row in rows):
        return "abstain", "stale_or_disputed_metadata", None
    if any("full_text_hash" in row and row["full_text_hash"] != patches._raw(text)
           for row, text in ((page, page["text"]), (evidence, evidence["source_text"]))):
        return "abstain", "snapshot_hash_mismatch", None
    scope = page.get(SCOPE)
    subject = _subject(scope)
    if (not subject or not _linked_identity(page, case, evidence)
            or not all(patches._label(page.get(k)) for k in ("merchant_id", "product_id", "source_root_id"))
            or any(row.get(SCOPE) != scope or any(k in row and row[k] != scope.get(k)
                   for k in ("region", "model", "variant", "sku", "brand", "branch"))
                   for row in rows)):
        return "abstain", "scope_mismatch", None
    statements = _statements(scope, subject, case["atom"])
    if not statements:
        return "abstain", "unsupported_scope_or_value", None
    quote, expected_question = statements
    source = evidence["source_text"]
    span = evidence["evidence_span"]
    if (page.get("content_scope") != "full_text" or evidence.get("content_scope") != "full_text"
            or evidence.get("raw_source_hash") != patches._raw(source) or source != quote
            or span["quote"] != quote or span["start"] != 0 or span["end"] != len(source)):
        return "abstain", "noncanonical_evidence", None
    if question != expected_question:
        return "abstain", "question_scope_mismatch", None
    layers = case["layers"]
    site = layers.get("site")
    if site not in ("present", "missing"):
        return "collect", "site_unknown", None
    if layers.get("conflict") or not _current(layers, day):
        return "abstain", "stale_or_disputed_metadata", None
    paths = [_source_path(row["source_url"]) for row in (page, evidence)]
    branches = [re.findall(r"/(?:stores?|shops?|branch(?:es)?)/([^/]+)", path) for path in paths]
    if branches[0] != branches[1] or len(set(branches[0])) > 1:
        return "abstain", "scope_mismatch", None
    text = page["text"]
    if site == "present":
        if text.count(quote) != 1 or not re.search(r"(?:^|。)\s*" + re.escape(quote), text):
            return "abstain", "site_evidence_mismatch", None
        text = text.replace(quote, "", 1)
    elif (paths[0] == paths[1]
          or evidence.get("document_id") == page["document_id"]
          or evidence["source_root_id"].strip() == page["source_root_id"].strip()):
        return "abstain", "possible_existing_claim", None
    anchor = case["anchor"]["text"]
    if text.strip() and not _neutral_page(text, scope, subject, anchor):
        return "abstain", "check_existing_scope", None
    for key, failure in (("kb", "extraction_gap"), ("retrieval", "retrieval_gap"), ("context", "context_gap")):
        if type(layers.get(key)) is not bool:
            return "collect", "unobserved_layer", None
        if not layers[key]:
            return "internal_fix", failure, None
    if site == "present":
        return "noop", "already_supported", None
    patch = patches._patch(page, case, evidence)
    patch["risk"] = "scope_and_conditions_require_review"
    return "edit", "verified_fact_missing", patch


def propose(page, case, question, *, synthetic=False):
    return _snapshot(page, case, question, synthetic, date.today())


def _snapshot(page, case, question, synthetic, review_day):
    """Reconstruct a preview. Only a signed undo can use an earlier approval day."""
    patches._verify_page(page, case, synthetic)
    action, reason, patch = _decide(page, case, question, synthetic, review_day)
    body = {
        "strategy": "scoped_copy_v1", "synthetic": synthetic, "document_id": page["document_id"],
        "action": action, "reason": reason, "parent_hash": case["parent_hash"],
        "raw_parent_hash": case["raw_parent_hash"], "case_hash": canonical_hash(case),
        "page_hash": canonical_hash(page), "question_hash": canonical_hash(question),
        "patch": patch, "review_status": "pending",
    }
    return {**body, "proposal_id": canonical_hash(body)}


def reviewed_text(page, case, question, proposal, review, *, synthetic=False):
    """Recheck after preview and bind the decision to this exact input and question."""
    checked = propose(page, case, question, synthetic=synthetic)
    patches._required(canonical_hash(proposal) == canonical_hash(checked)
                      and checked["action"] == "edit", "proposal changed")
    statuses = ("synthetic_accept", "synthetic_reject") if synthetic else ("approved", "rejected")
    patches._required(review.get("proposal_id") == proposal["proposal_id"] and patches._label(review.get("reviewer_id"))
                      and review.get("status") in statuses
                      and review.get("origin") == ("synthetic" if synthetic else "user_attested"),
                      "invalid scoped decision")
    text = page["text"]
    if review["status"] == statuses[1]:
        return text
    patch = proposal["patch"]
    start = patch["start"]
    candidate = text[:start] + patch["after"] + text[start + len(patch["before"]):]
    patches._required(text_hash(candidate) == patch["result_hash"] and
                      patches.rollback(candidate, patch["inverse_patch"]) == text, "round-trip mismatch")
    return candidate
