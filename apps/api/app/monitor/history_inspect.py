"""Read-only history association. Official stats never invent IDs from same-text."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.models import Merchant, MonitorBatch, MonitorHistoryLink, MonitorQuestion, MonitorRun
from app.monitor.history_links import effective_question_ids
from app.monitor.questions import normalize_text

OFFICIAL = "official"
SAME_TEXT = "same_text"
UNMATCHED = "unmatched"
CONFLICT = "conflict"
PREVIEW = "preview"
CONFIRMED = "confirmed"
ROLLED_BACK = "rolled_back"

NOTE = "默认只读预览。同文探索不计正式统计。用户确认后才写入关联，且不改写 MonitorRun.question_id。"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str:
    if value is None:
        return ""
    stamp = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return stamp.isoformat()


def _snapshot_ids(snapshot: dict | None) -> list[str]:
    snap = snapshot if isinstance(snapshot, dict) else {}
    ids = [str(item) for item in (snap.get("question_ids") or []) if item]
    if not ids:
        ids = [str(row.get("id") or "") for row in (snap.get("questions") or []) if row.get("id")]
    return [item for item in ids if item]


def _run_dict(run: MonitorRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "batch_id": run.batch_id,
        "merchant_id": run.merchant_id,
        "question_id": run.question_id,
        "prompt_text": run.prompt_text or "",
        "platform": run.platform or "",
        "model": run.model or "",
        "model_version": run.model_version or "",
        "status": run.status,
        "web_search": bool(run.web_search),
    }


def _empty_counts() -> dict[str, int]:
    return {
        "official_n": 0,
        "same_text_n": 0,
        "conflict_n": 0,
        "unmatched_n": 0,
        "eligible_n": 0,
        "missing_question_id_n": 0,
        "run_n": 0,
    }


def _bucket_of(row: dict[str, Any]) -> str:
    reliability = row.get("reliability")
    column = row.get("column")
    if reliability == CONFIRMED or column == OFFICIAL:
        return OFFICIAL
    if reliability == CONFLICT:
        return CONFLICT
    if reliability == UNMATCHED:
        return UNMATCHED
    return SAME_TEXT


def _payload(*, merchant_id: str, batch_id: str, write: bool, rows: list[dict[str, Any]], extra: dict | None = None) -> dict[str, Any]:
    counts = _empty_counts()
    buckets = {OFFICIAL: [], SAME_TEXT: [], CONFLICT: [], UNMATCHED: []}
    for row in rows:
        counts["run_n"] += 1
        if not row.get("stored_question_id"):
            counts["missing_question_id_n"] += 1
        if row.get("eligible_to_confirm"):
            counts["eligible_n"] += 1
        bucket = _bucket_of(row)
        buckets[bucket].append(row)
        counts[f"{bucket}_n"] += 1
    body = {
        "status": "ok",
        "merchant_id": merchant_id,
        "batch_id": batch_id,
        "write": write,
        "backfill": False,
        "note": NOTE,
        "counts": counts,
        "official": buckets[OFFICIAL],
        "same_text": buckets[SAME_TEXT],
        "conflict": buckets[CONFLICT],
        "unmatched": buckets[UNMATCHED],
        "local_windows_connected": None,
    }
    if extra:
        body.update(extra)
    return body


def _classify_one(
    *,
    run: dict[str, Any],
    living_by_id: dict[str, MonitorQuestion] | dict[str, dict],
    by_norm: dict[str, list],
    snapshot_ids: list[str],
    confirmed_ids: set[str],
    link: MonitorHistoryLink | None,
) -> dict[str, Any]:
    stored = str(run.get("question_id") or "") or None
    prompt = str(run.get("prompt_text") or "")
    key = normalize_text(prompt)
    reasons: list[str] = []
    merchant_ok = True
    candidates: list[str] = []
    for item in by_norm.get(key, []):
        qid = item.id if hasattr(item, "id") else str(item.get("id") or "")
        if qid:
            candidates.append(qid)
    candidates = list(dict.fromkeys(candidates))

    if link is not None and link.reliability == CONFIRMED and link.question_id:
        return {
            "run_id": run.get("id"),
            "batch_id": run.get("batch_id") or "",
            "prompt_text": prompt,
            "platform": run.get("platform") or "",
            "model": run.get("model") or "",
            "stored_question_id": stored,
            "candidate_ids": [link.question_id],
            "candidate_question_id": link.question_id,
            "reliability": CONFIRMED,
            "column": OFFICIAL,
            "eligible_to_confirm": False,
            "reasons": ["已确认关联，计入正式统计。"],
            "link_id": link.id,
            "original_batch_ok": True,
            "unique_ok": True,
            "merchant_ok": True,
        }

    if stored and stored in living_by_id:
        living = living_by_id[stored]
        living_merchant = living.merchant_id if hasattr(living, "merchant_id") else str(living.get("merchant_id") or "")
        if living_merchant and run.get("merchant_id") and living_merchant != run.get("merchant_id"):
            merchant_ok = False
            reasons.append("商家归属不一致。")
            return _row_out(run, stored, candidates, None, CONFLICT, "unlinked", False, reasons, link, False, True, merchant_ok)
        reasons.append("运行已带有效题目编号。")
        return _row_out(run, stored, [stored], stored, OFFICIAL, OFFICIAL, False, reasons, link, True, True, True)

    unique_ok = len(candidates) == 1
    if not candidates:
        reasons.append("完整实际问句无匹配。")
        return _row_out(run, stored, [], None, UNMATCHED, "unlinked", False, reasons, link, False, True, merchant_ok)
    if not unique_ok:
        reasons.append("完整实际问句匹配到多个题目，冲突。")
        return _row_out(run, stored, candidates, None, CONFLICT, "unlinked", False, reasons, link, False, False, merchant_ok)

    candidate = candidates[0]
    original_ok = bool(snapshot_ids) and candidate in snapshot_ids
    if not snapshot_ids:
        reasons.append("原始批次快照无题目编号，无法证明原批次成员。")
        original_ok = False
    elif candidate not in snapshot_ids:
        reasons.append("同文候选属于其他批次或未列入本批快照，仅探索统计。")
        original_ok = False
    if candidate not in confirmed_ids:
        reasons.append("候选题目未在已确认题库版本中。")
    eligible = unique_ok and original_ok and candidate in confirmed_ids and merchant_ok
    if eligible:
        reasons.append("唯一无冲突且属原批次已确认题目，待用户确认后才写入。")
    else:
        reasons.append("同文探索不计正式统计，不得猜填题目编号。")
    return _row_out(
        run,
        stored,
        candidates,
        candidate,
        SAME_TEXT,
        SAME_TEXT,
        eligible,
        reasons,
        link,
        original_ok,
        unique_ok,
        merchant_ok,
    )


def _row_out(
    run: dict[str, Any],
    stored: str | None,
    candidates: list[str],
    candidate: str | None,
    reliability: str,
    column: str,
    eligible: bool,
    reasons: list[str],
    link: MonitorHistoryLink | None,
    original_ok: bool,
    unique_ok: bool,
    merchant_ok: bool,
) -> dict[str, Any]:
    shown = reliability
    if link is not None and link.reliability == ROLLED_BACK:
        reasons = [*reasons, "先前确认已回滚。"]
    elif link is not None and link.reliability == PREVIEW and reliability == SAME_TEXT:
        shown = PREVIEW
    return {
        "run_id": run.get("id"),
        "batch_id": run.get("batch_id") or "",
        "prompt_text": run.get("prompt_text") or "",
        "platform": run.get("platform") or "",
        "model": run.get("model") or "",
        "stored_question_id": stored,
        "candidate_ids": candidates,
        "candidate_question_id": candidate,
        "reliability": shown,
        "column": column,
        "eligible_to_confirm": eligible,
        "reasons": reasons,
        "link_id": link.id if link is not None else None,
        "original_batch_ok": original_ok,
        "unique_ok": unique_ok,
        "merchant_ok": merchant_ok,
    }


def inspect_runs(
    db: Session,
    *,
    merchant_id: str,
    batch_id: str | None = None,
    run_ids: list[str] | None = None,
) -> dict[str, Any]:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    query = select(MonitorRun).where(MonitorRun.merchant_id == merchant_id)
    if batch_id:
        query = query.where(MonitorRun.batch_id == batch_id)
    if run_ids:
        query = query.where(MonitorRun.id.in_(run_ids))
    runs = list(db.scalars(query.order_by(MonitorRun.created_at)).all())
    questions = list(db.scalars(select(MonitorQuestion).where(MonitorQuestion.merchant_id == merchant_id)).all())
    living_by_id = {row.id: row for row in questions}
    by_norm: dict[str, list[MonitorQuestion]] = defaultdict(list)
    confirmed_ids: set[str] = set()
    for row in questions:
        by_norm[normalize_text(row.text)].append(row)
        if row.bank_status == "confirmed":
            confirmed_ids.add(row.id)
    batches = {row.batch_id for row in runs if row.batch_id}
    snapshots: dict[str, list[str]] = {}
    for bid in batches:
        batch = db.get(MonitorBatch, bid)
        snapshots[bid] = _snapshot_ids(batch.question_snapshot if batch else None)
    links = {
        row.run_id: row
        for row in db.scalars(select(MonitorHistoryLink).where(MonitorHistoryLink.merchant_id == merchant_id)).all()
        if not run_ids or row.run_id in run_ids
    }
    classified = [
        _classify_one(
            run=_run_dict(run),
            living_by_id=living_by_id,
            by_norm=by_norm,
            snapshot_ids=snapshots.get(run.batch_id or "", []),
            confirmed_ids=confirmed_ids,
            link=links.get(run.id),
        )
        for run in runs
    ]
    effective = effective_question_ids(db, runs)
    extra = {
        "effective_question_ids": effective,
        "official_run_ids": [rid for rid, qid in effective.items() if qid],
    }
    return _payload(merchant_id=merchant_id, batch_id=batch_id or "", write=False, rows=classified, extra=extra)


def inspect_export(payload: dict, *, backfill: bool = False) -> dict[str, Any]:
    """Classify an uploaded report. Never writes. Default refuses backfill."""
    if backfill:
        raise HTTPException(status_code=409, detail="导出材料默认不回填。只读核查。")
    root = payload.get("export") if isinstance(payload.get("export"), dict) and "evidence_sources" in (payload.get("export") or {}) else payload
    if "evidence_sources" not in root and isinstance(payload.get("export"), dict):
        root = payload
    sources = root.get("evidence_sources") if isinstance(root, dict) else {}
    runs = list((sources or {}).get("monitor_runs") or root.get("runs") or [])
    job = root.get("job") if isinstance(root.get("job"), dict) else {}
    merchant_id = str(job.get("merchant_id") or "")
    have_by_norm: dict[str, list[dict[str, str]]] = defaultdict(list)
    for run in runs:
        qid = str(run.get("question_id") or "")
        if not qid:
            continue
        have_by_norm[normalize_text(str(run.get("prompt_text") or ""))].append(
            {"id": qid, "batch_id": str(run.get("batch_id") or ""), "merchant_id": merchant_id}
        )
    living = {item["id"]: item for items in have_by_norm.values() for item in items}
    classified: list[dict[str, Any]] = []
    for run in runs:
        prompt = str(run.get("prompt_text") or "")
        key = normalize_text(prompt)
        stored = str(run.get("question_id") or "") or None
        siblings = have_by_norm.get(key, [])
        snapshot_ids = [item["id"] for item in siblings if item["batch_id"] == str(run.get("batch_id") or "")]
        # Exported sibling IDs can suggest a text match, but do not establish
        # membership in the local confirmed bank, even within the same batch.
        fake_by_norm = {key: [{"id": item["id"], "merchant_id": merchant_id} for item in siblings]}
        classified.append(
            _classify_one(
                run={
                    "id": run.get("id"),
                    "batch_id": run.get("batch_id") or "",
                    "merchant_id": merchant_id,
                    "question_id": stored,
                    "prompt_text": prompt,
                    "platform": run.get("platform") or "",
                    "model": run.get("model") or "",
                },
                living_by_id=living,
                by_norm=fake_by_norm,
                snapshot_ids=snapshot_ids,
                confirmed_ids=set(),
                link=None,
            )
        )
    extra = {
        "source": "export",
        "labeled": "export_unreviewed",
        "windows_local_db": False,
        "auto_filled_n": 0,
    }
    return _payload(merchant_id=merchant_id, batch_id="", write=False, rows=classified, extra=extra)


def _append_audit(link: MonitorHistoryLink, action: str, **fields: Any) -> None:
    audit = dict(link.audit or {})
    events = list(audit.get("events") or [])
    events.append({"at": _iso(_now()), "action": action, **fields})
    audit["events"] = events
    link.audit = audit
    flag_modified(link, "audit")


def persist_preview(db: Session, *, merchant_id: str, batch_id: str | None = None, run_ids: list[str] | None = None) -> dict[str, Any]:
    inspected = inspect_runs(db, merchant_id=merchant_id, batch_id=batch_id, run_ids=run_ids)
    written = 0
    for bucket in ("official", "same_text", "conflict", "unmatched"):
        for row in inspected[bucket]:
            if row["reliability"] == CONFIRMED or row["column"] == OFFICIAL:
                continue
            link = db.get(MonitorHistoryLink, row["link_id"]) if row.get("link_id") else None
            if link is None:
                existing = db.scalar(select(MonitorHistoryLink).where(MonitorHistoryLink.run_id == row["run_id"]))
                link = existing
            if link is None:
                link = MonitorHistoryLink(
                    id=str(uuid4()),
                    merchant_id=merchant_id,
                    run_id=row["run_id"],
                    batch_id=row.get("batch_id") or None,
                    question_id=row.get("candidate_question_id"),
                    match_kind="exact_prompt_text",
                    prompt_text=row.get("prompt_text") or "",
                    platform=row.get("platform") or "",
                    model=row.get("model") or "",
                    reasons=list(row.get("reasons") or []),
                    candidate_ids=list(row.get("candidate_ids") or []),
                    reliability=PREVIEW if row["reliability"] in {SAME_TEXT, PREVIEW, OFFICIAL} else row["reliability"],
                )
                db.add(link)
            if link.reliability == CONFIRMED:
                continue
            link.question_id = row.get("candidate_question_id")
            if row["reliability"] in {CONFLICT, UNMATCHED}:
                link.reliability = row["reliability"]
            else:
                link.reliability = PREVIEW
            _append_audit(link, "preview", candidate=row.get("candidate_question_id"), reasons=row.get("reasons"))
            written += 1
    db.flush()
    inspected = inspect_runs(db, merchant_id=merchant_id, batch_id=batch_id)
    inspected["write"] = True
    inspected["preview_written_n"] = written
    return inspected


def confirm_links(
    db: Session,
    *,
    merchant_id: str,
    confirmed: bool,
    run_ids: list[str] | None = None,
    batch_id: str | None = None,
) -> dict[str, Any]:
    if not confirmed:
        raise HTTPException(status_code=409, detail="未确认不会写入历史关联。")
    inspected = inspect_runs(db, merchant_id=merchant_id, batch_id=batch_id, run_ids=run_ids)
    eligible = [row for row in inspected["same_text"] if row.get("eligible_to_confirm")]
    already = {row["run_id"] for row in inspected["official"] if row.get("reliability") == CONFIRMED}
    if run_ids:
        wanted = set(run_ids)
        skipped = [rid for rid in run_ids if rid not in {row["run_id"] for row in eligible} | already]
        if skipped:
            raise HTTPException(status_code=409, detail="只能确认唯一无冲突且属原批次的候选，不得把同文探索当正式编号。")
        eligible = [row for row in eligible if row["run_id"] in wanted]
    confirmed_n = 0
    run_ids_touched: list[str] = []
    for row in eligible:
        run = db.get(MonitorRun, row["run_id"])
        if run is None or run.merchant_id != merchant_id:
            continue
        stored_before = run.question_id
        link = db.scalar(select(MonitorHistoryLink).where(MonitorHistoryLink.run_id == run.id))
        if link is None:
            link = MonitorHistoryLink(
                id=str(uuid4()),
                merchant_id=merchant_id,
                run_id=run.id,
                batch_id=run.batch_id,
                question_id=row["candidate_question_id"],
                match_kind="exact_prompt_text",
                prompt_text=row.get("prompt_text") or run.prompt_text,
                platform=row.get("platform") or run.platform,
                model=row.get("model") or run.model,
                reasons=list(row.get("reasons") or []),
                candidate_ids=list(row.get("candidate_ids") or []),
                reliability=CONFIRMED,
            )
            db.add(link)
        if link.reliability != CONFIRMED:
            link.question_id = row["candidate_question_id"]
            link.reliability = CONFIRMED
            link.confirmed_at = _now()
            link.rolled_back_at = None
            _append_audit(
                link,
                "confirm",
                candidate=row["candidate_question_id"],
                stored_question_id=stored_before,
            )
            confirmed_n += 1
        run_ids_touched.append(run.id)
        # Non-destructive: never write MonitorRun.question_id.
        if stored_before != run.question_id:
            run.question_id = stored_before
    db.flush()
    out = inspect_runs(db, merchant_id=merchant_id, batch_id=batch_id)
    out["write"] = True
    out["confirmed_n"] = confirmed_n
    out["idempotent"] = confirmed_n == 0 and bool(already or run_ids_touched)
    return out


def rollback_links(
    db: Session,
    *,
    merchant_id: str,
    run_ids: list[str] | None = None,
    batch_id: str | None = None,
) -> dict[str, Any]:
    query = select(MonitorHistoryLink).where(MonitorHistoryLink.merchant_id == merchant_id, MonitorHistoryLink.reliability == CONFIRMED)
    if run_ids:
        query = query.where(MonitorHistoryLink.run_id.in_(run_ids))
    links = list(db.scalars(query).all())
    if batch_id:
        allowed = {row.id for row in db.scalars(select(MonitorRun).where(MonitorRun.batch_id == batch_id)).all()}
        links = [row for row in links if row.run_id in allowed]
    rolled = 0
    for link in links:
        link.reliability = ROLLED_BACK
        link.rolled_back_at = _now()
        _append_audit(link, "rollback", previous=CONFIRMED)
        rolled += 1
    db.flush()
    out = inspect_runs(db, merchant_id=merchant_id, batch_id=batch_id)
    out["write"] = True
    out["rolled_back_n"] = rolled
    return out
