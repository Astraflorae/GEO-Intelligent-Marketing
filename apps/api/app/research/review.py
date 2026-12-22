"""Stateless review of local copies. Never fetch URLs, store the upload, or publish it."""

import hmac
import json
import secrets
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import copy_intake, copy_retest, scoped_copy
from .bm25 import tokenize
from .dataset import canonical_url, text_hash
from .manifest import canonical_hash
from .patches import apply_review, propose, rollback

router = APIRouter(prefix="/research/review", tags=["research"])
FIXTURES = Path(__file__).resolve().parents[4] / "research/fixtures"
# The local app runs as one worker. Restarting invalidates ephemeral undo receipts.
_SESSION = secrets.token_bytes(32)


class Material(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: dict
    case: dict
    question: str = Field(min_length=1, max_length=400)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    material: Material
    preview_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    reviewer: str = Field(min_length=1, max_length=60)
    action: Literal["accept", "reject", "undo"]
    candidate_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    candidate_text: str | None = Field(default=None, max_length=513000)
    acceptance_receipt: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


@router.get("/samples")
def samples(extended: bool = False) -> list[Material]:
    def rows(name):
        return [json.loads(line) for line in (FIXTURES / "bm25" / name).read_text(encoding="utf-8").splitlines()]

    cases = json.loads((FIXTURES / "patches/cases.json").read_text(encoding="utf-8"))
    pages = {p["document_id"]: p for p in rows("documents.jsonl")}
    # Only the facts recorded in each case are in scope. None are holdout prompts.
    questions = {"jia-family": "周末营业时间和儿童餐椅的安排是什么？", "yi-menu": "哪些店每周三供应素食套餐？",
                 "bing-order": "清晨取餐时间是几点？"}
    original = [Material(page=pages[c["document_id"]], case=c, question=questions[c["document_id"]])
                for c in cases]
    if extended:
        extra = json.loads((FIXTURES / "scoped_copies.json").read_text(encoding="utf-8"))
        original.extend(Material.model_validate(m) for m in extra)
    return original


def _inspect(item, *, undo=False):
    page, case = item.page, item.case
    synthetic = page.get("origin") == "synthetic"
    if not item.question.strip() or len(item.model_dump_json().encode("utf-8")) > 512_000:
        raise HTTPException(422, "请检查问题和副本，单份材料上限为 512 KB。")
    try:
        atom = case["atom"]
        fields = [page["document_id"], page["text"], page["source_url"], case["merchant_id"],
                  case["product_id"], case["as_of"], atom["attribute"], atom["condition"]]
        if not all(isinstance(x, str) and x.strip() for x in fields):
            raise ValueError("invalid page fields")
        if urlsplit(page["source_url"]).query or urlsplit(page["source_url"]).fragment:
            raise ValueError("no signed URLs")
        if case.get("evidence"):
            source = case["evidence"]
            canonical_url(source["source_url"])
            if (urlsplit(source["source_url"]).query or urlsplit(source["source_url"]).fragment
                    or not all(isinstance(x, str) for x in (source["evidence_span"]["quote"], source["source_text"],
                                                           source["valid_from"], source["valid_until"]))):
                raise ValueError("invalid quote")
        review_day = date.today()
        copy_intake.recheck(page, case, item.question, review_day)
        if not synthetic:
            if undo:
                review_day = date.fromisoformat(case["as_of"])
            host = urlsplit(page["source_url"]).hostname or ""
            if (not host or host.endswith(".test") or not page.get("origin") or not case.get("origin")
                    or not page.get("source_root_id") or review_day > date.today()
                    or case.get("as_of") != review_day.isoformat()):
                raise HTTPException(422, "仅接受来源明确、已在当天复核的获准副本。演示资料必须标注 synthetic。")
        if scoped_copy.is_scoped(page, case):
            decision = scoped_copy._snapshot(page, case, item.question, synthetic, review_day)
        else:
            decision = propose(page, case, synthetic=synthetic)
        topic = atom["attribute"].removesuffix("数量") or atom["attribute"]
        if (decision["action"] in {"edit", "noop"} and
                (topic not in item.question or atom["condition"] not in item.question)):
            raise HTTPException(422, "复测问题须明确包含本次核对的属性和适用条件。请核对后重新导入。")
        binding = canonical_hash({"question": item.question, "proposal": decision["proposal_id"]})
        return {"preview_id": binding, "proposal": decision}
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError) as exc:
        raise HTTPException(422, "材料未通过核对，请检查原文哈希、来源、使用与改编许可、审核记录及修改位置。") from exc


@router.post("/prepare")
def prepare(form: copy_intake.CopyIntake) -> dict:
    """Derive a review input without making the later editorial decision."""
    try:
        item = Material.model_validate(copy_intake.build(form, date.today()))
    except copy_intake.IntakeError as exc:
        raise HTTPException(422, str(exc)) from None
    except (ValueError, TypeError, OverflowError):
        raise HTTPException(422, "请检查原文、来源地址与录入内容。") from None
    return {"material": item, "preview": _inspect(item)}


@router.post("/preview")
def preview(item: Material) -> dict:
    return _inspect(item)


def _measure(text: str, question: str, quote: str) -> dict:
    terms = sorted(t for t in set(tokenize(question)) if len(t) > 1)
    matches = sorted(set(terms).intersection(tokenize(text)))
    return {"text": text, "hash": text_hash(text), "terms": terms, "matches": matches,
            "exact_quote": quote in text if quote else None}


def _receipt(request: Decision, text: str) -> str:
    # Binds a previous acceptance to the reviewer, exact copy, question and proposal.
    # This proves continuity within a running instance, not a person's identity.
    digest = canonical_hash([request.preview_id, request.reviewer.strip(), text, "accepted"])
    return hmac.digest(_SESSION, digest.encode("ascii"), "sha256").hex()


@router.post("/decide")
def decide(request: Decision) -> dict:
    item = request.material
    undo = request.action == "undo"
    # Authenticate the exact previously accepted text before considering a historical date.
    if undo and (not request.candidate_text or request.candidate_hash != text_hash(request.candidate_text)
                 or not hmac.compare_digest(request.acceptance_receipt or "", _receipt(request, request.candidate_text))):
        raise HTTPException(409, "无法核对本次通过记录或副本版本。服务重启后请重新审核原始材料。")
    checked = _inspect(item, undo=undo)
    proposal = checked["proposal"]
    if checked["preview_id"] != request.preview_id:
        raise HTTPException(409, "预览后材料或问题发生变化，请重新核对。")
    if proposal["action"] != "edit" or not request.reviewer.strip():
        raise HTTPException(422, "仅可处理允许修改的提案，请填写复核人代号。")
    if not undo and any(x is not None for x in (
            request.candidate_hash, request.candidate_text, request.acceptance_receipt)):
        raise HTTPException(422, "仅撤销时需要候选副本与通过记录。")
    record = _record(request, checked, datetime.now(timezone.utc).isoformat())
    if request.action == "accept":
        record["acceptance_receipt"] = _receipt(request, record["after"]["text"])
    return record


def _record(request: Decision, checked: dict, timestamp: str) -> dict:
    """Pure reconstruction. The caller must check the proposal and any prior accepted text."""
    item = request.material
    proposal = checked["proposal"]
    synthetic = proposal["synthetic"]
    undo = request.action == "undo"
    accept = request.action != "reject"
    status = ("synthetic_accept" if accept else "synthetic_reject") if synthetic else (
        "approved" if accept else "rejected")
    review = {"reviewer_id": request.reviewer.strip(), "proposal_id": proposal["proposal_id"],
              "status": status, "origin": "synthetic" if synthetic else "user_attested"}
    if undo:
        # Do not issue a new acceptance or apply stale evidence on the day of restoration.
        if request.candidate_hash != proposal["patch"]["result_hash"]:
            raise HTTPException(409, "候选副本与通过版本不一致。")
        text = request.candidate_text
    elif scoped_copy.is_scoped(item.page, item.case):
        text = scoped_copy.reviewed_text(item.page, item.case, item.question, proposal, review, synthetic=synthetic)
    else:
        variant, _ = apply_review(item.page, item.case, proposal, review, synthetic=synthetic)
        text = variant["text"]
    quote = proposal["patch"]["evidence_span"]["quote"]
    def check(text):
        return _measure(text, item.question, quote)

    before, after = check(item.page["text"]), check(text)
    restored = None
    if undo:
        restored = check(rollback(text, proposal["patch"]["inverse_patch"]))
        if restored != before:
            raise HTTPException(409, "无法恢复原文。")
        review["status"] = "synthetic_undone" if synthetic else "undone"
    return {**checked, "review": review, "operation": request.action,
            "acceptance_receipt": None, "current_hash": (restored or after)["hash"],
            "recorded_at": timestamp, "question": item.question,
            "before": before, "after": after, "restored": restored, "published": False,
            "metric": "local_question_terms_and_exact_quote", "model_calls": 0}



class Replay(BaseModel):
    model_config = ConfigDict(extra="forbid")
    material: Material
    preview: dict | None = None
    records: list[dict] | None = Field(default=None, min_length=1, max_length=2)


def _same(actual, expected):
    # Do not accept bools in place of counts or vice versa.
    if canonical_hash(actual) != canonical_hash(expected):
        raise HTTPException(409, "记录与当前复算结果不一致。请核对材料、问题、版本和操作顺序。")


def _record_time(value: str, last: datetime | None) -> datetime:
    moment = datetime.fromisoformat(value)
    if (moment.tzinfo is None or moment.utcoffset() != timezone.utc.utcoffset(None)
            or moment > datetime.now(timezone.utc) or (last is not None and moment < last)):
        raise ValueError("invalid timestamp")
    return moment


@router.post("/replay")
def replay(bundle: Replay) -> dict:
    """Recheck exported data without granting access or minting an undo receipt."""
    try:
        if len(bundle.model_dump_json().encode("utf-8")) > 8_000_000:
            raise HTTPException(422, "复核记录过大，请选择小于 8 MB 的文件。")
        checked = _inspect(bundle.material)
        result = dict(material=bundle.material, preview=checked, records=[], can_undo=False,
                      reviewer="", mode="diagnosis", checks=["材料与问题", "诊断及证据"])
        if bundle.model_fields_set == {"material", "preview"} and bundle.preview is not None:
            if checked["proposal"]["action"] == "edit":
                raise ValueError("expected a decision")
            _same(bundle.preview, checked)
            return result
        if (bundle.model_fields_set != {"material", "records"} or not bundle.records
                or checked["proposal"]["action"] != "edit"):
            raise ValueError("unexpected record type")
        operations = [r["operation"] for r in bundle.records]
        if operations not in (["accept"], ["reject"], ["accept", "undo"]):
            raise ValueError("unknown sequence")
        reviewer = bundle.records[0]["review"]["reviewer_id"]
        if not isinstance(reviewer, str) or not reviewer.strip() or reviewer != reviewer.strip():
            raise ValueError("missing reviewer")
        last = None
        for row in bundle.records:
            raw = dict(row)
            supplied = raw.pop("acceptance_receipt", None)
            if supplied is not None and row["operation"] != "accept":
                raise ValueError("unexpected receipt")
            last = _record_time(row["recorded_at"], last)
            # For the inverse, use only the locally recomputed forward result.
            prior = result["records"][0]["after"] if result["records"] else {}
            request = Decision(material=bundle.material, preview_id=checked["preview_id"], reviewer=reviewer,
                               action=row["operation"], candidate_hash=prior.get("hash"),
                               candidate_text=prior.get("text"), acceptance_receipt=supplied)
            expected = _record(request, checked, row["recorded_at"])
            expected.pop("acceptance_receipt")
            _same(raw, expected)
            result["records"].append(expected)
            if supplied and operations == ["accept"]:
                result["can_undo"] = hmac.compare_digest(supplied, _receipt(request, expected["after"]["text"]))
        result.update(mode="decision", reviewer=reviewer)
        result["checks"].extend(["操作顺序与代号", "副本全文与版本", "同题词项与原句"])
        if len(operations) == 2:
            result["checks"].append("撤销后逐字还原")
        return result
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError, RecursionError) as exc:
        raise HTTPException(422, "记录格式、操作顺序或时间有误，请选择完整的复核或诊断记录。") from exc


@router.post("/retest")
def retest(bundle: Replay) -> dict:
    """Recompute every decision before using its texts, without issuing an undo receipt."""
    checked = replay(bundle)
    if not checked["records"]:
        raise HTTPException(422, "请先通过或驳回一份副本，再进行同题检索。")
    try:
        return copy_retest.retest(checked["material"].model_dump(), checked["records"])
    except ValueError:
        raise HTTPException(422, "单个版本最多检索 4096 个片段，请保留完整材料并交人工核对。") from None
