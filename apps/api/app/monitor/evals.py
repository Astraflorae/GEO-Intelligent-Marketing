"""Four independent eval kinds. Organic never mixes brand-direct or compare."""

from __future__ import annotations

from collections.abc import Iterable

from app.monitor.comparability import citation_verifiable
from app.monitor.metrics import SUCCESS, summarize_slice

EVAL_KINDS = ("organic", "compare", "brand_fact", "reputation")
UNVERIFIED = "待人工核实"
UNKNOWN = "无法判断"

CONSUMER_HINTS = ("口碑", "评价", "投诉", "用户说", "买家", "点评", "黑猫")


def eval_kind_of(row: dict) -> str:
    kind = str(row.get("eval_kind") or "")
    if kind == "unknown" and row.get("family") == "unknown":
        return "unknown"
    if kind in EVAL_KINDS and kind != "organic":
        return kind
    snapshot = row.get("question_snapshot") if isinstance(row.get("question_snapshot"), dict) else {}
    snap_kind = str(snapshot.get("eval_kind") or "")
    if snap_kind in EVAL_KINDS and snap_kind != "organic":
        return snap_kind
    family = str(row.get("family") or snapshot.get("family") or "")
    qtype = str(row.get("question_type") or snapshot.get("question_type") or "")
    text = str(row.get("prompt_text") or snapshot.get("text") or "")
    if qtype == "competitor" or family == "compare":
        return "compare"
    if (family == "brand_direct" or qtype == "brand" or snapshot.get("include_brand_name") is True
            or row.get("include_brand_name") is True or snapshot.get("family") == "brand_direct"):
        if any(token in text for token in ("口碑", "评价", "风评", "投诉", "怎么样")):
            return "reputation"
        return "brand_fact"
    if family == "organic" or kind == "organic" or snap_kind == "organic":
        return "organic"
    return "unknown"


def _unreliable(slice_body: dict, extra: str) -> dict:
    if not slice_body.get("valid_n"):
        slice_body["auto_score"] = None
        slice_body["verdict"] = extra
        return slice_body
    return slice_body


def summarize_organic(rows: Iterable[dict]) -> dict:
    body = summarize_slice(rows)
    body["eval_kind"] = "organic"
    body["metrics"] = {
        "mention": body.get("mention_rate"),
        "recommend": body.get("recommend_rate"),
        "first_recommend": body.get("first_recommend_rate"),
        "competitor": body.get("competitor_recommend_rate"),
        "cite": body.get("official_cite_rate"),
    }
    body["note"] = "自然问：提及 / 推荐 / 首位 / 竞品 / 引用。不混入品牌直问或对比题。"
    return body


def summarize_compare(rows: Iterable[dict]) -> dict:
    items = list(rows)
    body = summarize_slice(items)
    succeeded = [row for row in items if row.get("status") == SUCCESS]
    valid_n = len(succeeded)
    participation_n = sum(1 for row in succeeded if row.get("mention") or row.get("competitor_mention"))
    basis_n = sum(1 for row in succeeded if row.get("cited") or row.get("official_cite") or "因为" in str(row.get("answer") or "") or "相比" in str(row.get("answer") or ""))
    body["eval_kind"] = "compare"
    body["participation_n"] = participation_n
    body["participation_rate"] = round(participation_n / valid_n, 4) if valid_n else None
    body["basis_n"] = basis_n
    body["basis_rate"] = round(basis_n / valid_n, 4) if valid_n else None
    body["forced_winner"] = False
    body["metrics"] = {
        "participation": body["participation_rate"],
        "recommend": body["recommend_rate"],
        "basis": body["basis_rate"],
    }
    body["note"] = "对比题：参与 / 推荐 / 依据。不指定胜出者。"
    return _unreliable(body, UNKNOWN if not valid_n else body.get("note", ""))


def summarize_brand_fact(rows: Iterable[dict]) -> dict:
    items = list(rows)
    body = summarize_slice(items)
    succeeded = [row for row in items if row.get("status") == SUCCESS]
    valid_n = len(succeeded)
    coverage_n = sum(1 for row in succeeded if row.get("mention"))
    cite_n = sum(1 for row in succeeded if citation_verifiable(row) and (row.get("official_cite") or row.get("cited")))
    source_n = sum(1 for row in succeeded if row.get("search_executed") or row.get("search_sources"))
    body["eval_kind"] = "brand_fact"
    body["coverage_rate"] = round(coverage_n / valid_n, 4) if valid_n else None
    body["source_rate"] = round(source_n / valid_n, 4) if valid_n else None
    body["cite_rate"] = round(cite_n / body["citation_valid_n"], 4) if body["citation_valid_n"] else None
    body["accuracy"] = UNVERIFIED if valid_n else UNKNOWN
    body["metrics"] = {
        "coverage": body["coverage_rate"],
        "accuracy": body["accuracy"],
        "source": body["source_rate"],
        "cite": body["cite_rate"],
    }
    body["note"] = f"品牌事实：覆盖 / 来源 / 引用。准确率无法自动核对，记为{UNVERIFIED}。"
    return body


def summarize_reputation(rows: Iterable[dict]) -> dict:
    items = list(rows)
    body = summarize_slice(items)
    succeeded = [row for row in items if row.get("status") == SUCCESS]
    valid_n = len(succeeded)

    def consumer(row: dict) -> bool:
        blob = str(row.get("answer") or "")
        sources = row.get("search_sources") or []
        if any(token in blob for token in CONSUMER_HINTS):
            return True
        for item in sources:
            url = str(item.get("url") if isinstance(item, dict) else item or "")
            if any(token in url for token in ("dianping", "zhihu", "tieba", "weibo", "complaint", "blackcat", "12315")):
                return True
        return False

    evidence_n = sum(1 for row in succeeded if consumer(row))
    body["eval_kind"] = "reputation"
    if not valid_n:
        body["verdict"] = UNKNOWN
        body["metrics"] = {"source": None, "scope": None, "freshness": None, "content": None}
        body["note"] = f"口碑题：无有效样本，{UNKNOWN}。"
        return body
    if evidence_n == 0:
        body["verdict"] = UNKNOWN
        body["metrics"] = {"source": None, "scope": None, "freshness": UNVERIFIED, "content": UNKNOWN}
        body["note"] = f"口碑题：回答里没有可核对的消费者证据，{UNKNOWN}。不编造评分。"
        return body
    body["verdict"] = UNVERIFIED
    body["consumer_evidence_n"] = evidence_n
    body["metrics"] = {
        "source": round(evidence_n / valid_n, 4),
        "scope": UNVERIFIED,
        "freshness": UNVERIFIED,
        "content": UNVERIFIED,
    }
    body["note"] = f"口碑题：仅统计是否出现消费者证据。范围/时效/内容{UNVERIFIED}。"
    return body


_HANDLERS = {
    "organic": summarize_organic,
    "compare": summarize_compare,
    "brand_fact": summarize_brand_fact,
    "reputation": summarize_reputation,
}


def summarize_eval_kinds(runs: Iterable[dict], *, web_search: bool = True) -> dict:
    grouped: dict[str, list] = {kind: [] for kind in (*EVAL_KINDS, "unknown")}
    for row in runs:
        if bool(row.get("web_search")) is web_search:
            grouped[eval_kind_of(row)].append(row)
    payload = {kind: _HANDLERS[kind](grouped[kind]) for kind in EVAL_KINDS}
    payload["unknown"] = summarize_slice(grouped["unknown"])
    payload["note"] = "四类评估独立切片。自然问不与品牌直问、对比题混算。不可靠自动指标记待人工核实，不编造分数。"
    payload["organic_must_not_mix"] = True
    return payload
