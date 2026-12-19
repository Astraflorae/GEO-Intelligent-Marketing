"""Official MonitorQuestion.id for stats. Same-text exploration does not count."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.models import MonitorQuestion, MonitorRun


def _as_run_id(row: MonitorRun | dict) -> str:
    if isinstance(row, dict):
        return str(row.get("id") or "")
    return str(row.id)


def _as_question_id(row: MonitorRun | dict) -> str:
    if isinstance(row, dict):
        return str(row.get("question_id") or "")
    return str(row.question_id or "")


def _history_confirmed_map(db: Session, run_ids: list[str]) -> dict[str, str]:
    if not run_ids:
        return {}
    try:
        names = set(inspect(db.get_bind()).get_table_names())
    except Exception:
        return {}
    if "monitor_history_links" not in names:
        return {}
    try:
        rows = db.execute(
            text(
                "SELECT run_id, question_id FROM monitor_history_links "
                "WHERE reliability = 'confirmed' AND run_id = ANY(:ids)"
            ),
            {"ids": run_ids},
        ).all()
    except Exception:
        db.rollback()
        return {}
    return {str(run_id): str(question_id) for run_id, question_id in rows if run_id and question_id}


def effective_question_ids(db: Session, runs: Iterable[MonitorRun | dict]) -> dict[str, str]:
    """Map run.id → official MonitorQuestion.id.

    Confirmed history links (023) win. Otherwise keep the stored FK if the
    question still exists. Never invent an id by matching prompt text.
    """
    rows = list(runs)
    run_ids = [_as_run_id(row) for row in rows if _as_run_id(row)]
    linked = _history_confirmed_map(db, run_ids)
    raw_ids = {qid for qid in (_as_question_id(row) for row in rows) if qid}
    living: set[str] = set()
    if raw_ids:
        living = set(db.scalars(select_ids(raw_ids)).all()) if raw_ids else set()
    out: dict[str, str] = {}
    for row in rows:
        rid = _as_run_id(row)
        if not rid:
            continue
        if linked.get(rid):
            out[rid] = linked[rid]
            continue
        qid = _as_question_id(row)
        if qid and qid in living:
            out[rid] = qid
    return out


def select_ids(raw_ids: set[str]):
    from sqlalchemy import select

    return select(MonitorQuestion.id).where(MonitorQuestion.id.in_(list(raw_ids)))


def annotate_run_dicts(db: Session, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ids = effective_question_ids(db, rows)
    for row in rows:
        rid = str(row.get("id") or "")
        official = ids.get(rid) or ""
        row["official_question_id"] = official or None
        if official:
            row["question_id"] = row.get("question_id") or official
    return rows
