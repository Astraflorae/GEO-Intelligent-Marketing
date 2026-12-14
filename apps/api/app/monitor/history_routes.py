from __future__ import annotations

from pydantic import BaseModel, Field, StrictBool
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.monitor.history_inspect import confirm_links, inspect_export, inspect_runs, persist_preview, rollback_links

router = APIRouter(prefix="/history", tags=["history"])


class ExportInspectIn(BaseModel):
    export: dict = Field(default_factory=dict)
    backfill: StrictBool = False


class HistoryWriteIn(BaseModel):
    merchant_id: str
    batch_id: str | None = None
    run_ids: list[str] = Field(default_factory=list)
    confirmed: StrictBool = False


@router.get("/health")
def health() -> dict[str, object]:
    return {"status": "ok", "write": False, "local_windows_connected": False}


@router.get("/inspect")
def inspect(
    merchant_id: str = Query(...),
    batch_id: str | None = None,
    db: Session = Depends(get_db),
) -> dict:
    return inspect_runs(db, merchant_id=merchant_id, batch_id=batch_id)


@router.get("/links")
def links(
    merchant_id: str = Query(...),
    batch_id: str | None = None,
    db: Session = Depends(get_db),
) -> dict:
    return inspect_runs(db, merchant_id=merchant_id, batch_id=batch_id)


@router.post("/inspect-export")
def inspect_export_route(body: ExportInspectIn) -> dict:
    payload = body.export if body.export else {}
    return inspect_export(payload, backfill=bool(body.backfill))


@router.post("/preview")
def preview(body: HistoryWriteIn, db: Session = Depends(get_db)) -> dict:
    out = persist_preview(
        db,
        merchant_id=body.merchant_id,
        batch_id=body.batch_id,
        run_ids=body.run_ids or None,
    )
    db.commit()
    return out


@router.post("/confirm")
def confirm(body: HistoryWriteIn, db: Session = Depends(get_db)) -> dict:
    out = confirm_links(
        db,
        merchant_id=body.merchant_id,
        confirmed=bool(body.confirmed),
        run_ids=body.run_ids or None,
        batch_id=body.batch_id,
    )
    db.commit()
    return out


@router.post("/rollback")
def rollback(body: HistoryWriteIn, db: Session = Depends(get_db)) -> dict:
    out = rollback_links(
        db,
        merchant_id=body.merchant_id,
        run_ids=body.run_ids or None,
        batch_id=body.batch_id,
    )
    db.commit()
    return out
