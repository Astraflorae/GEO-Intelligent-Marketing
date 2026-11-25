from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.knowledge.display import LABEL_OK
from app.knowledge.credibility import item_display_label, score_library
from app.models import (
    INDUSTRIES,
    Competitor,
    Conversation,
    CrawlJob,
    DiagnosisReport,
    KnowledgeItem,
    KnowledgeLibrary,
    Merchant,
    MonitoringTask,
    PagePassage,
    RetrievalQuery,
)
from app.schemas import MerchantIn, MerchantOut

CONFIRM_DELETE = "确认删除"
CONFIRM_CLEAR_ALL = "清空全部商家"

router = APIRouter(prefix="/merchants", tags=["merchants"])


def _to_out(merchant: Merchant) -> MerchantOut:
    return MerchantOut(
        id=merchant.id,
        name=merchant.name,
        site=merchant.site,
        industry=merchant.industry,
        city=merchant.city,
        competitors=[item.name for item in merchant.competitors],
    )


def _query(q: str, industry: str):
    statement = select(Merchant).options(selectinload(Merchant.competitors)).order_by(Merchant.created_at.asc(), Merchant.id.asc())
    if industry:
        if industry not in INDUSTRIES:
            raise HTTPException(status_code=422, detail="请选择行业。")
        statement = statement.where(Merchant.industry == industry)
    keyword = q.strip()
    if keyword:
        escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        statement = statement.where(or_(Merchant.name.ilike(pattern, escape="\\"), Merchant.site.ilike(pattern, escape="\\")))
    return statement


@router.get("", response_model=list[MerchantOut])
def list_merchants(q: str = "", industry: str = "", db: Session = Depends(get_db)) -> list[MerchantOut]:
    rows = db.scalars(_query(q, industry)).all()
    return [_to_out(row) for row in rows]


@router.post("", response_model=MerchantOut, status_code=201)
def create_merchant(body: MerchantIn, db: Session = Depends(get_db)) -> MerchantOut:
    merchant = Merchant(name=body.name, site=body.site, industry=body.industry, city=body.city)
    merchant.competitors = [Competitor(name=name, sort_order=index) for index, name in enumerate(body.competitors)]
    db.add(merchant)
    db.commit()
    created = db.scalar(select(Merchant).options(selectinload(Merchant.competitors)).where(Merchant.id == merchant.id))
    if created is None:
        raise HTTPException(status_code=500, detail="商家已写入，但读取失败。")
    return _to_out(created)


@router.get("/count")
def count_merchants(db: Session = Depends(get_db)) -> dict[str, int]:
    total = db.scalar(select(func.count()).select_from(Merchant))
    return {"total": total or 0}


class MerchantIdsIn(BaseModel):
    merchant_ids: list[UUID] = Field(default_factory=list, max_length=500)
    confirm: str = ""


def _merchants_by_ids(db: Session, ids: list[str] | None) -> list[Merchant]:
    statement = select(Merchant).options(selectinload(Merchant.competitors)).order_by(Merchant.created_at.asc(), Merchant.id.asc())
    if ids is not None:
        if not ids:
            return []
        statement = statement.where(Merchant.id.in_(ids))
    return list(db.scalars(statement).all())


def _impact(db: Session, merchants: list[Merchant]) -> dict[str, object]:
    relations = [_relations(db, merchant) for merchant in merchants]
    def total(key: str) -> int:
        return sum(int(row[key] or 0) for row in relations)

    return {
        "merchant_count": len(merchants),
        "names": [merchant.name for merchant in merchants],
        "knowledge_items": total("knowledge_items"),
        "passages": total("passages"),
        "crawl_jobs": total("crawl_jobs"),
        "diagnosis_reports": total("diagnosis_reports"),
        "monitoring_tasks": total("monitoring_tasks"),
        "conversations": total("conversations"),
        "retrieval_queries": total("retrieval_queries"),
        "deleted": [
            f"商家 {len(merchants)} 个（含竞品）",
            f"结构化知识 {total('knowledge_items')} 条",
            f"网页正文 {total('passages')} 块",
            f"采集记录 {total('crawl_jobs')} 次",
            f"诊断报告 {total('diagnosis_reports')} 份",
            f"监测任务 {total('monitoring_tasks')} 个",
            f"这些商家的对话 {total('conversations')} 段",
            f"这些商家的检索记录 {total('retrieval_queries')} 条",
        ],
        "kept": [
            "未选中的其他商家及其知识",
            "数据库表结构、索引与 alembic 修订",
            "服务端配置与 .env（含密钥，不会删除）",
            "V4 诊断规则与监测平台名单",
        ],
        "note": "清空知识库可以只删资料并保留商家。删除商家会连带该商家的知识、采集、诊断、监测任务和对话。不会删表、不会改配置文件。",
    }


def _purge_merchant(db: Session, merchant: Merchant) -> None:
    running = db.scalar(select(CrawlJob.id).where(CrawlJob.merchant_id == merchant.id, CrawlJob.status == "running"))
    if running is not None:
        raise HTTPException(status_code=409, detail=f"「{merchant.name}」采集还在进行，不能删除。")
    for row in list(db.scalars(select(Conversation).where(Conversation.merchant_id == merchant.id)).all()):
        db.delete(row)
    for row in list(db.scalars(select(RetrievalQuery).where(RetrievalQuery.merchant_id == merchant.id)).all()):
        db.delete(row)
    for row in list(db.scalars(select(DiagnosisReport).where(DiagnosisReport.merchant_id == merchant.id)).all()):
        db.delete(row)
    tasks = list(
        db.scalars(
            select(MonitoringTask)
            .options(selectinload(MonitoringTask.prompts), selectinload(MonitoringTask.platforms))
            .where(MonitoringTask.merchant_id == merchant.id)
        ).all()
    )
    for row in tasks:
        db.delete(row)
    db.flush()
    library = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant.id))
    if library is not None:
        items = list(db.scalars(select(KnowledgeItem).where(KnowledgeItem.library_id == library.id)).all())
        passages = list(db.scalars(select(PagePassage).where(PagePassage.library_id == library.id)).all())
        jobs = list(db.scalars(select(CrawlJob).where(CrawlJob.merchant_id == merchant.id)).all())
        for passage in passages:
            db.delete(passage)
        for item in items:
            item.job_id = None
            item.page_id = None
        db.flush()
        for item in items:
            db.delete(item)
        db.flush()
        for job in jobs:
            db.delete(job)
        db.flush()
        db.delete(library)
        db.flush()
    db.delete(merchant)


@router.post("/impact")
def merchant_impact(payload: MerchantIdsIn, db: Session = Depends(get_db)) -> dict[str, object]:
    ids = [str(item) for item in payload.merchant_ids] if payload.merchant_ids else None
    merchants = _merchants_by_ids(db, ids)
    if payload.merchant_ids and len(merchants) != len(set(ids or [])):
        raise HTTPException(status_code=404, detail="有商家没有找到。")
    return _impact(db, merchants)


@router.post("/batch-delete")
def batch_delete_merchants(payload: MerchantIdsIn, db: Session = Depends(get_db)) -> dict[str, object]:
    if not payload.merchant_ids:
        raise HTTPException(status_code=422, detail="请选择要删除的商家。")
    if payload.confirm != CONFIRM_DELETE:
        raise HTTPException(status_code=422, detail="请输入「确认删除」以确认。")
    ids = [str(item) for item in payload.merchant_ids]
    merchants = _merchants_by_ids(db, ids)
    if len(merchants) != len(set(ids)):
        raise HTTPException(status_code=404, detail="有商家没有找到。")
    impact = _impact(db, merchants)
    for merchant in merchants:
        _purge_merchant(db, merchant)
    db.commit()
    return {"deleted": len(merchants), "impact": impact}


@router.post("/clear")
def clear_all_merchants(payload: MerchantIdsIn, db: Session = Depends(get_db)) -> dict[str, object]:
    if payload.confirm != CONFIRM_CLEAR_ALL:
        raise HTTPException(status_code=422, detail="请输入「清空全部商家」以确认。")
    merchants = _merchants_by_ids(db, None)
    impact = _impact(db, merchants)
    for merchant in merchants:
        _purge_merchant(db, merchant)
    db.commit()
    return {"deleted": len(merchants), "impact": impact}


def _relations(db: Session, merchant: Merchant) -> dict[str, object]:
    library = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant.id))
    stored = list(db.scalars(select(KnowledgeItem).where(KnowledgeItem.library_id == library.id)).all()) if library else []
    items = len(stored)
    confirmed = sum(item.review_status == "confirmed" for item in stored)
    trusted = sum(item.review_status != "rejected" and item_display_label(item) == LABEL_OK for item in stored)
    attention = sum(
        item.review_status != "rejected"
        and (
            item.trust_status == "conflict"
            or bool(item.conflict_group_id)
            or int(item.credibility_score or 0) < 40
            or item.freshness_status == "stale"
        )
        for item in stored
    )
    passages = int(db.scalar(select(func.count()).select_from(PagePassage).where(PagePassage.library_id == library.id)) or 0) if library else 0
    jobs = int(db.scalar(select(func.count()).select_from(CrawlJob).where(CrawlJob.merchant_id == merchant.id)) or 0)
    tasks = int(db.scalar(select(func.count()).select_from(MonitoringTask).where(MonitoringTask.merchant_id == merchant.id)) or 0)
    reports = int(db.scalar(select(func.count()).select_from(DiagnosisReport).where(DiagnosisReport.merchant_id == merchant.id)) or 0)
    conversations = int(db.scalar(select(func.count()).select_from(Conversation).where(Conversation.merchant_id == merchant.id)) or 0)
    retrieval_queries = int(db.scalar(select(func.count()).select_from(RetrievalQuery).where(RetrievalQuery.merchant_id == merchant.id)) or 0)
    blockers: list[str] = []
    if tasks:
        blockers.append(f"监测任务 {tasks} 个")
    if reports:
        blockers.append(f"诊断报告 {reports} 份")
    if library is not None:
        blockers.append("知识库")
    if jobs and library is None:
        blockers.append(f"采集记录 {jobs} 次")
    detail = "没有挡住删除的关联数据。" if not blockers else "数据库不允许直接删除，需要先处理：" + "、".join(blockers) + "。这些外键限制不能跳过。可以只清空知识资料并保留商家。"
    return {
        "merchant_id": merchant.id,
        "library_id": library.id if library is not None else None,
        "knowledge_items": items,
        "confirmed_items": confirmed,
        "trusted_items": trusted,
        "attention_items": attention,
        "passages": passages,
        "crawl_jobs": jobs,
        "monitoring_tasks": tasks,
        "diagnosis_reports": reports,
        "conversations": conversations,
        "retrieval_queries": retrieval_queries,
        "blockers": blockers,
        "deleted": [
            "商家目录行与竞品",
            f"结构化知识 {items} 条",
            f"网页正文 {passages} 块",
            f"采集记录 {jobs} 次",
            f"诊断报告 {reports} 份",
            f"监测任务 {tasks} 个",
            f"该商家对话 {conversations} 段",
            f"该商家检索记录 {retrieval_queries} 条",
        ],
        "kept": [
            "其他商家及其知识",
            "数据库表结构与 alembic",
            "服务配置与 .env",
            "监测平台名单与诊断规则",
        ],
        "detail": detail,
    }


@router.put("/{merchant_id}", response_model=MerchantOut)
def update_merchant(merchant_id: str, body: MerchantIn, db: Session = Depends(get_db)) -> MerchantOut:
    merchant = db.scalar(select(Merchant).options(selectinload(Merchant.competitors)).where(Merchant.id == merchant_id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="没有找到这个商家。")
    site_changed = merchant.site != body.site
    merchant.name = body.name
    merchant.site = body.site
    merchant.industry = body.industry
    merchant.city = body.city
    merchant.competitors.clear()
    db.flush()
    merchant.competitors = [Competitor(name=name, sort_order=index) for index, name in enumerate(body.competitors)]
    library = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant.id))
    if site_changed and library is not None:
        score_library(db, library.id)
    db.commit()
    updated = db.scalar(select(Merchant).options(selectinload(Merchant.competitors)).where(Merchant.id == merchant.id))
    if updated is None:
        raise HTTPException(status_code=500, detail="商家已更新，但读取失败。")
    return _to_out(updated)


@router.get("/{merchant_id}/relations")
def merchant_relations(merchant_id: str, db: Session = Depends(get_db)) -> dict[str, object]:
    merchant = db.scalar(select(Merchant).where(Merchant.id == merchant_id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="没有找到这个商家。")
    return _relations(db, merchant)


@router.delete("/{merchant_id}", status_code=204)
def delete_merchant(merchant_id: str, db: Session = Depends(get_db)) -> Response:
    merchant = db.scalar(select(Merchant).options(selectinload(Merchant.competitors)).where(Merchant.id == merchant_id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="没有找到这个商家。")
    relations = _relations(db, merchant)
    blockers = relations["blockers"]
    if blockers:
        raise HTTPException(status_code=409, detail=str(relations["detail"]))
    db.delete(merchant)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="删除被数据库外键拦住了。请先处理监测任务、诊断报告或知识库，不能跳过这些限制。") from None
    return Response(status_code=204)
