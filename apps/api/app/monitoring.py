from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.adapters import PLATFORMS
from app.db import get_db
from app.models import Merchant, MonitoringPlatform, MonitoringPrompt, MonitoringTask
from app.schemas import TaskIn, TaskOut

router = APIRouter(prefix="/monitoring", tags=["monitoring"])
TASK_STATUS = "configured"


def _clean_keyword(value: str) -> str:
    return value.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _load(task_id: str, db: Session) -> MonitoringTask:
    task = db.scalar(
        select(MonitoringTask)
        .options(
            selectinload(MonitoringTask.prompts),
            selectinload(MonitoringTask.platforms),
            selectinload(MonitoringTask.merchant),
        )
        .where(MonitoringTask.id == task_id)
    )
    if task is None:
        raise HTTPException(status_code=404, detail="监测任务不存在。")
    return task


def _to_out(task: MonitoringTask) -> TaskOut:
    return TaskOut(
        id=task.id,
        merchant_id=task.merchant_id,
        merchant_name=task.merchant.name,
        task_name=task.task_name,
        status=task.status,
        description=task.description,
        prompts=[item.prompt_text for item in task.prompts],
        platforms=[item.platform_name for item in task.platforms],
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def _fill_children(task: MonitoringTask, body: TaskIn) -> None:
    task.prompts = [MonitoringPrompt(prompt_text=text, sort_order=index) for index, text in enumerate(body.prompts)]
    task.platforms = [MonitoringPlatform(platform_name=name, sort_order=index) for index, name in enumerate(body.platforms)]


def _replace_children(task: MonitoringTask, body: TaskIn, db: Session) -> None:
    task.prompts.clear()
    task.platforms.clear()
    db.flush()
    _fill_children(task, body)


@router.get("/platforms")
def list_platforms() -> list[dict[str, str | bool]]:
    return [{"name": item.name, "connected": item.connected} for item in PLATFORMS]


@router.get("/tasks", response_model=list[TaskOut])
def list_tasks(q: str = "", merchant_id: str = "", status: str = "", db: Session = Depends(get_db)) -> list[TaskOut]:
    if status and status != TASK_STATUS:
        raise HTTPException(status_code=422, detail="请选择任务状态。")
    statement = (
        select(MonitoringTask)
        .join(Merchant)
        .options(
            selectinload(MonitoringTask.prompts),
            selectinload(MonitoringTask.platforms),
            selectinload(MonitoringTask.merchant),
        )
        .order_by(MonitoringTask.created_at.desc(), MonitoringTask.id.desc())
    )
    if merchant_id:
        statement = statement.where(MonitoringTask.merchant_id == merchant_id)
    if status:
        statement = statement.where(MonitoringTask.status == status)
    keyword = _clean_keyword(q)
    if keyword:
        pattern = f"%{keyword}%"
        prompt_match = (
            select(MonitoringPrompt.id)
            .where(MonitoringPrompt.task_id == MonitoringTask.id, MonitoringPrompt.prompt_text.ilike(pattern, escape="\\"))
            .exists()
        )
        statement = statement.where(or_(MonitoringTask.task_name.ilike(pattern, escape="\\"), Merchant.name.ilike(pattern, escape="\\"), prompt_match))
    return [_to_out(row) for row in db.scalars(statement).unique().all()]


@router.post("/tasks", response_model=TaskOut, status_code=201)
def create_task(body: TaskIn, db: Session = Depends(get_db)) -> TaskOut:
    merchant = db.get(Merchant, str(body.merchant_id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    task = MonitoringTask(merchant_id=str(body.merchant_id), task_name=body.task_name, status=TASK_STATUS, description=body.description)
    _fill_children(task, body)
    db.add(task)
    db.commit()
    return _to_out(_load(task.id, db))


@router.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(task_id: str, db: Session = Depends(get_db)) -> TaskOut:
    return _to_out(_load(task_id, db))


@router.put("/tasks/{task_id}", response_model=TaskOut)
def update_task(task_id: str, body: TaskIn, db: Session = Depends(get_db)) -> TaskOut:
    task = _load(task_id, db)
    merchant = db.get(Merchant, str(body.merchant_id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    task.merchant_id = str(body.merchant_id)
    task.task_name = body.task_name
    task.description = body.description
    task.status = TASK_STATUS
    task.updated_at = datetime.now(timezone.utc)
    _replace_children(task, body, db)
    db.commit()
    return _to_out(_load(task.id, db))


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: str, db: Session = Depends(get_db)) -> Response:
    task = _load(task_id, db)
    db.delete(task)
    db.commit()
    return Response(status_code=204)

