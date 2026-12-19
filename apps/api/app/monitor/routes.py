from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.db import get_db
from app.models import (
    BrandAlias,
    Merchant,
    MonitorBankVersion,
    MonitorBatch,
    MonitorExperiment,
    MonitorQuestion,
    MonitorRun,
    MonitoringPlatform,
    MonitoringPrompt,
    MonitoringTask,
)
from app.monitor.adapters import describe_platforms, key_present, platform_by_id
from app.monitor.cost import estimate_runs
from app.monitor.ark import ark_settings, mask_key as mask_ark
from app.monitor.dashscope import dashscope_settings, mask_key as mask_dashscope
from app.monitor.errors import OUTCOME_LABEL, run_outcome, web_search_label
from app.monitor.limits import DEFAULT_TARGET, clamp_target
from app.monitor.comparability import report as comparability_report
from app.monitor.bank import (
    collect_materials,
    confirmed_question_ids,
    freeze_snapshot,
    industry_fit,
    infer_eval_kind,
    load_confirmed_version,
    open_draft_version,
    profile_from_materials,
    question_snapshot,
    similar_against,
    version_out,
)
from app.monitor.evals import summarize_eval_kinds
from app.monitor.history_links import annotate_run_dicts
from app.monitor.metrics import chart_payload, paired_compare, summarize
from app.monitor.questions import (
    contains_placeholder,
    dedupe,
    generate_questions,
    llm_organic,
    organic_product,
    usable,
)
from app.monitor.confirmation import consume, issue
from app.monitor.execution_scope import (
    build_batch_scope,
    build_connection_scope,
    build_generate_scope,
    build_retry_scope,
    build_run_scope,
)
from app.monitor.fake_adapter import FakeSearchAdapter
from app.monitor.service import create_runs, recompute_merchant_runs, request_cancel, spawn_batch
from app.schemas import TaskIn, TaskOut

router = APIRouter(prefix="/monitoring", tags=["monitoring"])
TASK_STATUS = "configured"
SHANGHAI = ZoneInfo("Asia/Shanghai")


def _shanghai_stamp(value: datetime | None) -> str:
    if value is None:
        return ""
    stamp = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return stamp.astimezone(SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")


def _merchant_name(db: Session, merchant_id: str) -> str:
    row = db.get(Merchant, merchant_id)
    return row.name if row else ""


def _clean_keyword(value: str) -> str:
    return value.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _load_task(task_id: str, db: Session) -> MonitoringTask:
    task = db.scalar(
        select(MonitoringTask)
        .options(
            selectinload(MonitoringTask.prompts),
            selectinload(MonitoringTask.platforms),
            selectinload(MonitoringTask.merchant),
            selectinload(MonitoringTask.questions),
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


def _fill_children(task: MonitoringTask, body: TaskIn, merchant: Merchant) -> None:
    task.prompts = [MonitoringPrompt(prompt_text=text, sort_order=index) for index, text in enumerate(body.prompts)]
    task.platforms = [MonitoringPlatform(platform_name=name, sort_order=index) for index, name in enumerate(body.platforms)]
    task.questions = [
        MonitorQuestion(
            merchant_id=merchant.id,
            question_type="brand" if merchant.name in text else "industry_rec",
            text=text,
            include_brand_name=merchant.name in text,
            sort_order=index,
        )
        for index, text in enumerate(body.prompts)
    ]


def _replace_children(task: MonitoringTask, body: TaskIn, merchant: Merchant, db: Session) -> None:
    task.prompts.clear()
    task.platforms.clear()
    task.questions.clear()
    db.flush()
    _fill_children(task, body, merchant)


@router.get("/platforms")
def list_platforms(debug: bool = False) -> list[dict]:
    return describe_platforms(debug=debug)


class ConnectionTestIn(BaseModel):
    platform: str = "qwen-web-search"
    live: bool = False
    debug: bool = False
    confirmed: StrictBool = False
    confirmation_token: str | None = None
    preview: bool = False


@router.post("/connection-test")
def connection_test(body: ConnectionTestIn, db: Session = Depends(get_db)) -> dict:
    spec = platform_by_id(body.platform)
    if spec is None:
        raise HTTPException(status_code=422, detail="未知平台。")
    qwen = body.platform.startswith("qwen")
    doubao = body.platform.startswith("doubao")
    cfg = dashscope_settings() if qwen else ark_settings() if doubao else {}
    configured = key_present(spec)
    protocol = "dashscope-native" if qwen else "ark-responses" if doubao else spec.kind
    payload = {
        "platform": body.platform,
        "configured": configured,
        "live": False,
        "called": False,
        "protocol": protocol,
        "not_consumer_qwen_app": True,
        "not_consumer_doubao_app": True,
        "note": "默认只检查服务端是否已配置对应密钥，不会调用付费接口。",
    }
    if body.debug and cfg and qwen:
        payload["dashscope"] = {
            "key_present": bool(cfg.get("api_key")),
            "key_masked": mask_dashscope(str(cfg.get("api_key") or "")),
            "region": cfg.get("region"),
            "base_url": cfg.get("base_url"),
            "model": cfg.get("model"),
            "search_strategy": cfg.get("search_strategy"),
        }
        payload["note"] = "调试：检查服务端环境变量，默认不调用付费接口。live=true 才会发请求。"
    if body.debug and cfg and doubao:
        payload["ark"] = {
            "key_present": bool(cfg.get("api_key")),
            "key_masked": mask_ark(str(cfg.get("api_key") or "")),
            "region": cfg.get("region"),
            "base_url": cfg.get("base_url"),
            "model": cfg.get("model"),
            "reasoning_effort": cfg.get("reasoning_effort"),
        }
        payload["note"] = "调试：检查服务端 ARK 环境变量，默认不调用付费接口。live=true 才会发请求。"
    if body.preview and not body.live:
        scope = build_connection_scope(body.platform)
        payload["preview"] = issue(db, scope)
        payload["ok"] = configured
        return payload
    if not body.live:
        payload["ok"] = configured
        return payload
    if body.confirmed is not True:
        raise HTTPException(status_code=409, detail="连接测试 live 模式需要先预览并确认。请用 preview=true 获取 confirmation_token。")
    if body.platform not in {"qwen-web-search", "qwen-chat", "doubao-web-search", "doubao-chat"}:
        raise HTTPException(status_code=422, detail="连接测试目前只覆盖通义与豆包官方接口。")
    if not configured:
        raise HTTPException(status_code=422, detail="尚未配置对应平台密钥，未发起请求。")
    from app.monitor.adapters import build_adapter

    scope = build_connection_scope(body.platform)
    consume(db, scope, confirmed=body.confirmed is True, token=body.confirmation_token)
    db.commit()
    adapter = FakeSearchAdapter(body.platform) if settings.monitor_fake_adapters else build_adapter(body.platform)
    result = adapter.search("连接测试：回复一个字「好」。")
    payload["live"] = True
    payload["called"] = True
    payload["ok"] = result.status == "succeeded"
    payload["status"] = result.status
    payload["error"] = result.error
    payload["search_requested"] = result.search_requested
    payload["search_executed"] = result.search_executed
    payload["latency_ms"] = result.latency_ms
    payload["model_version"] = result.model_version
    return payload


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
    _fill_children(task, body, merchant)
    db.add(task)
    db.commit()
    return _to_out(_load_task(task.id, db))


@router.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(task_id: str, db: Session = Depends(get_db)) -> TaskOut:
    return _to_out(_load_task(task_id, db))


@router.put("/tasks/{task_id}", response_model=TaskOut)
def update_task(task_id: str, body: TaskIn, db: Session = Depends(get_db)) -> TaskOut:
    task = _load_task(task_id, db)
    merchant = db.get(Merchant, str(body.merchant_id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    task.merchant_id = str(body.merchant_id)
    task.task_name = body.task_name
    task.description = body.description
    task.status = TASK_STATUS
    task.updated_at = datetime.now(timezone.utc)
    _replace_children(task, body, merchant, db)
    db.commit()
    return _to_out(_load_task(task.id, db))


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: str, db: Session = Depends(get_db)) -> Response:
    task = _load_task(task_id, db)
    db.delete(task)
    db.commit()
    return Response(status_code=204)


class QuestionIn(BaseModel):
    merchant_id: UUID
    task_id: UUID | None = None
    question_type: str
    text: str = Field(max_length=400)
    include_brand_name: bool = False
    audience: str = ""
    product: str = ""
    location: str = ""
    version: int = 1
    eval_kind: str = ""
    rationale: str = ""


class GenerateIn(BaseModel):
    merchant_id: UUID
    task_id: UUID | None = None
    audience: str = ""
    product: str = ""
    location: str = ""
    include_brand: bool = False
    family: str = "organic"
    replace: bool = False
    source: str = "auto"
    preview: bool = False
    confirmed: StrictBool = False
    confirmation_token: str | None = None


def _question_out(row: MonitorQuestion) -> dict:
    snap = question_snapshot(row)
    return {
        "id": row.id,
        "merchant_id": row.merchant_id,
        "task_id": row.task_id,
        "question_type": row.question_type,
        "text": row.text,
        "include_brand_name": row.include_brand_name,
        "audience": row.audience,
        "product": row.product,
        "location": row.location,
        "version": row.version,
        "sort_order": row.sort_order,
        "intent_p": row.intent_p or "",
        "intent_q": row.intent_q or "",
        "eval_kind": snap["eval_kind"],
        "family": snap["family"],
        "bank_status": getattr(row, "bank_status", "") or "legacy",
        "bank_version_id": getattr(row, "bank_version_id", None),
        "rationale": getattr(row, "rationale", "") or "",
        "evidence": getattr(row, "evidence", None) or {},
        "similar_warning": getattr(row, "similar_warning", None) or [],
        "industry_fit": getattr(row, "industry_fit", "") or "",
        "confirmed_at": row.confirmed_at.isoformat() if getattr(row, "confirmed_at", None) else "",
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "snapshot": snap,
    }


@router.get("/questions")
def list_questions(
    merchant_id: str = "",
    task_id: str = "",
    bank_version_id: str = "",
    bank_status: str = "",
    db: Session = Depends(get_db),
) -> list[dict]:
    statement = select(MonitorQuestion).order_by(MonitorQuestion.sort_order, MonitorQuestion.created_at)
    if merchant_id:
        statement = statement.where(MonitorQuestion.merchant_id == merchant_id)
    if task_id:
        statement = statement.where(MonitorQuestion.task_id == task_id)
    if bank_version_id:
        statement = statement.where(MonitorQuestion.bank_version_id == bank_version_id)
    if bank_status:
        statement = statement.where(MonitorQuestion.bank_status == bank_status)
    return [_question_out(row) for row in db.scalars(statement)]


@router.post("/questions", status_code=201)
def create_question(body: QuestionIn, db: Session = Depends(get_db)) -> dict:
    merchant = db.get(Merchant, str(body.merchant_id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    if body.question_type not in {"brand", "industry_rec", "geo_rec", "product_rec", "competitor", "decision"}:
        raise HTTPException(status_code=422, detail="请选择问题类型。")
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="请填写问题。")
    if contains_placeholder(text):
        raise HTTPException(status_code=422, detail="问题里不要写入「未填写」或「主力产品」这类占位词。")
    if not body.include_brand_name and merchant.name and merchant.name in text and body.question_type != "brand":
        raise HTTPException(status_code=422, detail="自然问句不应包含商家名。品牌直问请单独生成。")
    eval_kind = body.eval_kind if body.eval_kind in {"organic", "compare", "brand_fact", "reputation"} else infer_eval_kind(
        body.question_type, body.include_brand_name, text
    )
    draft = open_draft_version(db, merchant, source="human")
    question = MonitorQuestion(
        merchant_id=str(body.merchant_id),
        task_id=str(body.task_id) if body.task_id else None,
        question_type=body.question_type,
        text=text,
        include_brand_name=body.include_brand_name,
        audience=body.audience.strip(),
        product=body.product.strip(),
        location=body.location.strip(),
        version=body.version,
        eval_kind=eval_kind,
        bank_status="draft",
        bank_version_id=draft.id,
        rationale=body.rationale.strip() or "人工录入。",
        industry_fit=industry_fit(merchant.industry, body.product, body.location),
    )
    db.add(question)
    db.commit()
    db.refresh(question)
    return _question_out(question)


@router.put("/questions/{question_id}")
def update_question(question_id: str, body: QuestionIn, db: Session = Depends(get_db)) -> dict:
    question = db.get(MonitorQuestion, question_id)
    if question is None:
        raise HTTPException(status_code=404, detail="问题不存在。")
    if getattr(question, "bank_status", "") == "confirmed":
        merchant = db.get(Merchant, question.merchant_id)
        if merchant is None:
            raise HTTPException(status_code=404, detail="商家不存在。")
        draft = open_draft_version(db, merchant, source="human")
        forked = MonitorQuestion(
            merchant_id=question.merchant_id,
            task_id=str(body.task_id) if body.task_id else question.task_id,
            question_type=body.question_type,
            text=body.text.strip(),
            include_brand_name=body.include_brand_name,
            audience=body.audience.strip(),
            product=body.product.strip(),
            location=body.location.strip(),
            version=int(question.version or 1) + 1,
            eval_kind=body.eval_kind if body.eval_kind in {"organic", "compare", "brand_fact", "reputation"} else infer_eval_kind(
                body.question_type, body.include_brand_name, body.text
            ),
            bank_status="draft",
            bank_version_id=draft.id,
            rationale=body.rationale.strip() or "由已确认题目另开新版本，不覆盖历史题文。",
            industry_fit=industry_fit(merchant.industry, body.product, body.location),
        )
        db.add(forked)
        db.commit()
        db.refresh(forked)
        return {**_question_out(forked), "forked_from": question.id}
    question.question_type = body.question_type
    question.text = body.text.strip()
    question.include_brand_name = body.include_brand_name
    question.audience = body.audience.strip()
    question.product = body.product.strip()
    question.location = body.location.strip()
    question.version = body.version
    question.task_id = str(body.task_id) if body.task_id else None
    question.eval_kind = body.eval_kind if body.eval_kind in {"organic", "compare", "brand_fact", "reputation"} else infer_eval_kind(
        body.question_type, body.include_brand_name, question.text
    )
    if body.rationale.strip():
        question.rationale = body.rationale.strip()
    if question.bank_status == "draft":
        # A human save takes ownership even when the draft started as a rule or model suggestion.
        question.evidence = {**(question.evidence or {}), "draft_origin": "edited"}
    db.commit()
    db.refresh(question)
    return _question_out(question)


@router.delete("/questions/{question_id}", status_code=204)
def delete_question(question_id: str, db: Session = Depends(get_db)) -> Response:
    question = db.get(MonitorQuestion, question_id)
    if question is None:
        raise HTTPException(status_code=404, detail="问题不存在。")
    if getattr(question, "bank_status", "") == "confirmed":
        raise HTTPException(status_code=409, detail="已确认题目不能删除。请归档版本。")
    db.delete(question)
    db.commit()
    return Response(status_code=204)


def _persist_drafts(
    db: Session,
    merchant: Merchant,
    task_id: str | None,
    drafts: list[dict],
    existing_texts: list[str],
    version: MonitorBankVersion,
    replace_ids: set[str],
) -> list[MonitorQuestion]:
    created: list[MonitorQuestion] = []
    unique = dedupe(drafts, existing_texts)
    for draft in unique:
        text = str(draft["text"])
        if contains_placeholder(text):
            continue
        include = bool(draft["include_brand_name"])
        qtype = str(draft["question_type"])
        similar = similar_against(text, existing_texts)
        evidence = draft.get("evidence") if isinstance(draft.get("evidence"), dict) else {"item_ids": []}
        question = MonitorQuestion(
            merchant_id=merchant.id,
            task_id=task_id,
            question_type=qtype,
            text=text,
            include_brand_name=include,
            audience=str(draft.get("audience") or ""),
            product=str(draft.get("product") or ""),
            location=str(draft.get("location") or ""),
            sort_order=int(draft.get("sort_order") or 0),
            eval_kind=str(draft.get("eval_kind") or infer_eval_kind(qtype, include, text)),
            bank_status="draft",
            bank_version_id=version.id,
            rationale=str(draft.get("rationale") or ""),
            evidence={**evidence, "draft_origin": "generated"},
            similar_warning=similar,
            industry_fit=industry_fit(merchant.industry, str(draft.get("product") or ""), str(draft.get("location") or "")),
        )
        db.add(question)
        created.append(question)
        existing_texts.append(text)
    if not created:
        db.rollback()
        return []
    if replace_ids:
        # Delete only rows still owned by the generator at write time. If a concurrent
        # edit or confirmation won, keep the whole original batch and let the user reload.
        deleted = db.execute(delete(MonitorQuestion).where(
            MonitorQuestion.merchant_id == merchant.id,
            MonitorQuestion.bank_status == "draft",
            MonitorQuestion.task_id == task_id,
            MonitorQuestion.id.in_(replace_ids),
            MonitorQuestion.evidence["draft_origin"].astext == "generated",
        ).execution_options(synchronize_session=False))
        if deleted.rowcount != len(replace_ids):
            db.rollback()
            raise HTTPException(status_code=409, detail="草稿已有变动，未替换。请刷新后再试。")
    db.commit()
    return created


_PROFILE_FIELDS = ("product_classes", "scenes", "locations", "competitors")


def _draft_profile(db: Session, merchant: Merchant):
    """Refresh KB admission every time. Only explicit user edits survive a change in evidence."""
    materials = collect_materials(db, merchant)
    draft_row = db.scalar(
        select(MonitorBankVersion)
        .where(MonitorBankVersion.merchant_id == merchant.id, MonitorBankVersion.status == "draft")
        .order_by(MonitorBankVersion.version_number.desc())
    )
    saved = ((draft_row.snapshot or {}).get("business_profile") if draft_row is not None else None) or {}
    edited = []
    if isinstance(saved, dict) and saved.get("user_edited"):
        # Older manual profiles lack field-level metadata.
        for key in _PROFILE_FIELDS:
            if key in saved.get("edited_fields", _PROFILE_FIELDS) and saved.get(key):
                setattr(materials, key, [str(item) for item in saved[key] if str(item).strip()])
                edited.append(key)
    profile = profile_from_materials(materials)
    if edited:
        profile.update(user_edited=True, user_confirmed=bool(saved.get("user_confirmed")), edited_fields=edited)
    return materials, profile


@router.post("/questions/generate")
def generate(body: GenerateIn, db: Session = Depends(get_db)):
    merchant = db.get(Merchant, str(body.merchant_id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    task_id = str(body.task_id) if body.task_id else None
    materials, profile = _draft_profile(db, merchant)
    location = usable(body.location) or usable(materials.city) or usable(merchant.city)
    audience = usable(body.audience)
    product = usable(body.product) or (materials.product_classes[0] if materials.product_classes else "")
    family = "brand_direct" if body.include_brand or body.family == "brand_direct" else "organic"
    aliases = [row.alias for row in merchant.aliases]
    if family == "organic":
        product = organic_product(body.product, materials.product_classes, [merchant.name, *aliases])
        if not product:
            hint = profile.get("hint") or "请填写明确的商品品类，避免把品牌或型号作为自然问句的品类。"
            return {
                "ok": False,
                "questions": [],
                "hint": hint,
                "missing": materials.missing,
                "profile": profile,
                "refill": {"knowledge": True, "human_product": True},
            }
    llm_rows = None
    source = "knowledge" if materials.review in {"confirmed_kb", "official_unconfirmed"} else "human"
    if body.source in {"llm", "llm_extension"}:
        scope = build_generate_scope(
            db,
            merchant_id=merchant.id,
            source=body.source,
            family=family,
            product=usable(body.product) or product,
            location=location,
            audience=audience,
            replace=body.replace,
        )
        if body.preview:
            return issue(db, scope)
        if body.source == "llm_extension" and not settings.monitor_llm_extension:
            raise HTTPException(status_code=409, detail="模型扩展未开启。设置 MONITOR_LLM_EXTENSION=1 后才可调用。")
        if body.source == "llm_extension" and load_confirmed_version(db, merchant.id) is None:
            raise HTTPException(status_code=409, detail="模型扩展需要先有已确认题库版本。")
        if body.confirmed is not True:
            raise HTTPException(status_code=409, detail="未确认的模型扩展不会发起调用。默认只根据已确认知识或人工依据离线生成。")
        consume(db, scope, confirmed=body.confirmed is True, token=body.confirmation_token)
        db.commit()
        llm_rows = llm_organic(merchant, {"products": materials.product_classes}, location, audience, product)
        source = body.source
    # An unusable category or a filtered-out set of prompts must not erase
    # existing drafts. Replace only after usable questions have been built.
    existing = list(db.scalars(select(MonitorQuestion).where(MonitorQuestion.merchant_id == merchant.id)))
    replace_ids = {
        row.id for row in existing
        if body.replace and row.bank_status == "draft" and row.task_id == task_id
        and row.include_brand_name == (family == "brand_direct")
        and (row.evidence or {}).get("draft_origin") == "generated"
    }
    existing_texts = [row.text for row in existing if row.id not in replace_ids]
    drafts = generate_questions(
        industry=merchant.industry,
        location=location,
        audience=audience,
        product=product,
        brand=merchant.name,
        aliases=aliases,
        include_brand=family == "brand_direct",
        family=family,
        kb_products=materials.product_classes,
        llm_rows=llm_rows,
        existing=existing_texts,
        competitors=materials.competitors,
        scenes=materials.scenes,
        item_ids=materials.item_ids,
    )
    if not drafts:
        return []
    version = open_draft_version(db, merchant, source=source)
    snap = dict(version.snapshot or {})
    snap["business_profile"] = profile
    snap["materials_review"] = materials.review
    version.snapshot = snap
    created = _persist_drafts(db, merchant, task_id, drafts, existing_texts, version, replace_ids)
    return [_question_out(row) for row in created]


class ProfileIn(BaseModel):
    merchant_id: UUID
    product_classes: list[str] = Field(default_factory=list)
    scenes: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    competitors: list[str] = Field(default_factory=list)
    confirmed: StrictBool = False


@router.get("/profile")
def get_profile(merchant_id: str, db: Session = Depends(get_db)) -> dict:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    _, profile = _draft_profile(db, merchant)
    return profile


@router.post("/profile")
def save_profile(body: ProfileIn, db: Session = Depends(get_db)) -> dict:
    merchant = db.get(Merchant, str(body.merchant_id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    materials = collect_materials(db, merchant)
    edited = []
    for key in _PROFILE_FIELDS:
        values = [item.strip() for item in getattr(body, key) if item.strip()][:12]
        if values:
            setattr(materials, key, values)
            edited.append(key)
    profile = profile_from_materials(materials)
    profile["edited_fields"] = edited
    profile["user_edited"] = True
    profile["user_confirmed"] = bool(body.confirmed)
    version = open_draft_version(db, merchant, source="human" if body.confirmed else "knowledge")
    snap = dict(version.snapshot or {})
    snap["business_profile"] = profile
    version.snapshot = snap
    db.commit()
    return profile


@router.post("/questions/clear")
def clear_questions(merchant_id: str, task_id: str = "", db: Session = Depends(get_db)) -> dict:
    statement = delete(MonitorQuestion).where(
        MonitorQuestion.merchant_id == merchant_id,
        MonitorQuestion.bank_status == "draft",
    )
    if task_id:
        statement = statement.where(MonitorQuestion.task_id == task_id)
    result = db.execute(statement)
    db.commit()
    return {"deleted": result.rowcount or 0}


@router.get("/bank-versions")
def list_bank_versions(merchant_id: str, status: str = "", db: Session = Depends(get_db)) -> list[dict]:
    statement = select(MonitorBankVersion).where(MonitorBankVersion.merchant_id == merchant_id).order_by(MonitorBankVersion.version_number.desc())
    if status:
        statement = statement.where(MonitorBankVersion.status == status)
    rows = list(db.scalars(statement).all())
    return [version_out(row) for row in rows]


@router.get("/bank-versions/{version_id}")
def get_bank_version(version_id: str, db: Session = Depends(get_db)) -> dict:
    version = db.get(MonitorBankVersion, version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="题库版本不存在。")
    questions = list(
        db.scalars(
            select(MonitorQuestion)
            .where(MonitorQuestion.bank_version_id == version.id)
            .order_by(MonitorQuestion.sort_order)
        ).all()
    )
    return version_out(version, questions)


@router.post("/bank-versions/{version_id}/confirm")
def confirm_bank_version(version_id: str, db: Session = Depends(get_db)) -> dict:
    version = db.get(MonitorBankVersion, version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="题库版本不存在。")
    if version.status == "confirmed":
        return version_out(version)
    questions = list(
        db.scalars(
            select(MonitorQuestion)
            .where(MonitorQuestion.bank_version_id == version.id, MonitorQuestion.bank_status == "draft")
            .order_by(MonitorQuestion.sort_order)
        ).all()
    )
    if not questions:
        raise HTTPException(status_code=422, detail="没有可确认的草稿题目。")
    now = datetime.now(timezone.utc)
    version.status = "confirmed"
    version.confirmed_at = now
    for row in questions:
        row.bank_status = "confirmed"
        row.confirmed_at = now
    version.snapshot = freeze_snapshot(version, questions)
    db.commit()
    db.refresh(version)
    return version_out(version, questions)


class AliasIn(BaseModel):
    merchant_id: UUID
    aliases: list[str]


@router.get("/aliases")
def list_aliases(merchant_id: str, db: Session = Depends(get_db)) -> list[str]:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    rows = db.scalars(select(BrandAlias).where(BrandAlias.merchant_id == merchant_id).order_by(BrandAlias.sort_order))
    names = [merchant.name] + [row.alias for row in rows]
    return list(dict.fromkeys(names))


@router.put("/aliases")
def replace_aliases(body: AliasIn, db: Session = Depends(get_db)) -> list[str]:
    merchant = db.get(Merchant, str(body.merchant_id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    merchant.aliases.clear()
    db.flush()
    cleaned: list[str] = []
    for raw in body.aliases:
        text = raw.strip()
        if not text or text == merchant.name or text in cleaned:
            continue
        cleaned.append(text)
    merchant.aliases = [BrandAlias(alias=name, sort_order=index) for index, name in enumerate(cleaned)]
    db.commit()
    return [merchant.name] + cleaned


class BatchIn(BaseModel):
    merchant_id: UUID
    task_id: UUID | None = None
    question_ids: list[UUID] = Field(default_factory=list)
    version_id: UUID | None = None
    platforms: list[str] = Field(default_factory=list)
    experiment_id: UUID | None = None
    include_offline_control: bool = False
    repeats: int = Field(default=1, ge=1, le=5)
    trial: bool = False
    start: bool = True
    concurrency_mode: str = "adaptive"
    concurrency_target: int = DEFAULT_TARGET
    preview: bool = False
    confirmed: StrictBool = False
    confirmation_token: str | None = None


class EstimateIn(BatchIn):
    batch_id: UUID | None = None
    action: str = "batch_start"
    platform: str | None = None


class PaidConfirmIn(BaseModel):
    preview: bool = False
    confirmed: StrictBool = False
    confirmation_token: str | None = None


def _scope_from_estimate(body: EstimateIn, db: Session) -> dict:
    action = (body.action or "batch_start").strip()
    if action == "connection_test":
        if not body.platform:
            raise HTTPException(status_code=422, detail="请指定平台。")
        return build_connection_scope(body.platform)
    if action == "batch_retry":
        if body.batch_id is None:
            raise HTTPException(status_code=422, detail="请指定批次。")
        return build_retry_scope(db, str(body.batch_id))
    if action == "batch_run":
        if body.batch_id is None:
            raise HTTPException(status_code=422, detail="请指定批次。")
        return build_run_scope(db, str(body.batch_id))
    return build_batch_scope(
        db,
        action="batch_start",
        merchant_id=str(body.merchant_id),
        question_ids=[str(item) for item in body.question_ids],
        platforms=body.platforms,
        version_id=str(body.version_id) if body.version_id else None,
        repeats=body.repeats,
        trial=body.trial,
        include_offline_control=body.include_offline_control,
        batch_id=str(body.batch_id) if body.batch_id else None,
    )


def _run_out(run: MonitorRun) -> dict:
    evidence = run.evidence or {}
    outcome = run_outcome(
        status=run.status,
        web_search=run.web_search,
        search_executed=run.search_executed,
        search_requested=run.search_requested,
    )
    search_label = web_search_label(
        web_search=run.web_search,
        search_requested=run.search_requested,
        search_executed=run.search_executed,
        status=run.status,
    )
    return {
        "id": run.id,
        "batch_id": run.batch_id,
        "merchant_id": run.merchant_id,
        "question_id": run.question_id,
        "prompt_text": run.prompt_text,
        "platform": run.platform,
        "model": run.model,
        "kind": run.kind,
        "web_search": run.web_search,
        "status": run.status,
        "answer": run.answer,
        "citations": run.citations,
        "search_sources": run.search_sources,
        "cited_urls": evidence.get("citation_urls", []) if "citation_verifiable" in evidence else run.cited_urls,
        "citation_verifiable": evidence.get("citation_verifiable"),
        "search_requested": run.search_requested,
        "search_executed": run.search_executed,
        "search_call_count": run.search_call_count,
        "request_params": run.request_params,
        "model_version": run.model_version,
        "evidence": evidence,
        "latency_ms": run.latency_ms,
        "prompt_tokens": run.prompt_tokens,
        "completion_tokens": run.completion_tokens,
        "cost_cny": run.cost_cny,
        "http_status": run.http_status,
        "error_code": run.error_code,
        "request_id": run.request_id,
        "error_message": run.error_message,
        "outcome": outcome,
        "outcome_label": OUTCOME_LABEL.get(outcome, outcome),
        "status_label": OUTCOME_LABEL.get(outcome, run.status),
        "web_search_label": search_label,
        "created_at": run.created_at.isoformat() if run.created_at else "",
        "finished_at": run.finished_at.isoformat() if run.finished_at else "",
        "mention": evidence.get("mention"),
        "positive": evidence.get("positive"),
        "positive_sentiment": evidence.get("positive_sentiment") if run.status == "succeeded" else None,
        "negative": evidence.get("negative"),
        "cited": evidence.get("cited"),
        "first_place": evidence.get("first_recommend") if evidence.get("first_recommend") is not None else evidence.get("first_place"),
        "first_recommend": evidence.get("first_recommend") if evidence.get("first_recommend") is not None else (bool(evidence.get("first_place")) and bool(evidence.get("positive"))),
        "rank": evidence.get("rank"),
        "mention_rank": evidence.get("mention_rank", evidence.get("rank")),
        "recommend_rank": evidence.get("recommend_rank"),
        "competitor_mention": evidence.get("competitor_mention"),
        "competitor_recommend": evidence.get("competitor_recommend"),
        "official_cite": evidence.get("official_cite"),
        "family": evidence.get("family"),
        "eval_kind": evidence.get("eval_kind") or (evidence.get("question_snapshot") or {}).get("eval_kind"),
        "question_snapshot": evidence.get("question_snapshot") or {},
        "official_question_id": run.question_id,
        "timing": evidence.get("timing") or {},
        "scoring_version": evidence.get("scoring_version"),
        "brands": evidence.get("brands") or [],
    }


def _batch_out(batch: MonitorBatch, merchant_name: str = "") -> dict:
    progress = 0 if batch.total == 0 else int(round(100 * batch.done / batch.total))
    runtime = (batch.cost or {}).get("runtime") or {}
    elapsed = runtime.get("elapsed_s")
    local = _shanghai_stamp(batch.created_at)
    parts = [part for part in (merchant_name, f"{local}（上海）" if local else "", f"完成 {batch.done}/{batch.total}") if part]
    return {
        "id": batch.id,
        "merchant_id": batch.merchant_id,
        "merchant_name": merchant_name,
        "label": " · ".join(parts) if parts else "监测批次",
        "task_id": batch.task_id,
        "experiment_id": batch.experiment_id,
        "status": batch.status,
        "current_step": batch.current_step,
        "total": batch.total,
        "done": batch.done,
        "waiting": 0 if batch.status in {"completed", "cancelled", "failed"} else runtime.get("waiting"),
        "running": 0 if batch.status in {"completed", "cancelled", "failed"} else runtime.get("running"),
        "success": runtime.get("success"),
        "fail": runtime.get("fail"),
        "actual_concurrency": runtime.get("actual_concurrency") or 0,
        "concurrency_limit": runtime.get("limit"),
        "concurrency_mode": getattr(batch, "concurrency_mode", None) or runtime.get("mode") or "adaptive",
        "concurrency_target": getattr(batch, "concurrency_target", None) or runtime.get("target") or DEFAULT_TARGET,
        "elapsed_s": elapsed,
        "eta_s": runtime.get("eta_s"),
        "progress": progress,
        "error_message": batch.error_message,
        "cancel_warning": runtime.get("cancel_billing_warning") or "",
        "cost": batch.cost or {},
        "bank_version_id": getattr(batch, "bank_version_id", None),
        "question_snapshot": getattr(batch, "question_snapshot", None) or {},
        "status_label": {"queued": "排队中", "running": "运行中", "completed": "已完成", "cancelled": "已取消", "failed": "失败"}.get(
            batch.status, batch.status
        ),
        "created_at": batch.created_at.isoformat() if batch.created_at else "",
        "started_at": batch.started_at.isoformat() if batch.started_at else "",
        "finished_at": batch.finished_at.isoformat() if batch.finished_at else "",
    }


@router.post("/batches", status_code=201)
def start_batch(body: BatchIn, db: Session = Depends(get_db)) -> dict:
    merchant = db.get(Merchant, str(body.merchant_id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    task = _load_task(str(body.task_id), db) if body.task_id else None
    platforms = body.platforms or ([item.platform_name for item in task.platforms] if task else [])
    scope = build_batch_scope(
        db,
        action="batch_start",
        merchant_id=merchant.id,
        question_ids=[str(item) for item in body.question_ids],
        platforms=platforms,
        version_id=str(body.version_id) if body.version_id else None,
        repeats=body.repeats,
        trial=body.trial,
        include_offline_control=body.include_offline_control,
    )
    if body.preview:
        return issue(db, scope)
    if body.start and scope["live_platforms"]:
        consume(db, scope, confirmed=body.confirmed is True, token=body.confirmation_token)
        db.commit()
    if scope["runs"] > settings.monitor_max_runs_per_batch:
        raise HTTPException(
            status_code=422,
            detail=f"本批 {scope['runs']} 次调用超过上限（{settings.monitor_max_runs_per_batch} 次）。请减少问题、重复次数或平台。",
        )
    if scope.get("estimated_cny") is not None and scope["estimated_cny"] > settings.monitor_budget_cny:
        raise HTTPException(
            status_code=422,
            detail=f"预估 {scope['estimated_cny']} 元超过预算上限（{settings.monitor_budget_cny} 元）。未发起调用。",
        )
    questions = list(db.scalars(select(MonitorQuestion).where(MonitorQuestion.id.in_(scope["question_ids"]))))
    admitted = scope["platforms"]
    experiment_id = str(body.experiment_id) if body.experiment_id else None
    mode = "fixed" if body.concurrency_mode == "fixed" else "adaptive"
    target = clamp_target(body.concurrency_target)
    batch = create_runs(
        db,
        merchant_id=merchant.id,
        task=task,
        questions=questions,
        platforms=admitted,
        experiment_id=experiment_id,
        concurrency_mode=mode,
        concurrency_target=target,
        repeats=scope["repeats"],
        confirmation_scope=scope,
    )
    cost = estimate_runs(scope["live_platforms"] + [p for p in scope["platforms"] if p not in scope["live_platforms"]], len(questions))
    cost["runs"] = scope["runs"]
    cost["estimated_cny"] = scope.get("estimated_cny")
    cost["saved"] = True
    cost["offline_control"] = [p for p in scope["platforms"] if p not in scope["live_platforms"]]
    cost["live"] = scope["live_platforms"]
    cost["confirmation_scope"] = scope
    cost["trial"] = scope["trial"]
    stored = db.get(MonitorBatch, batch.id)
    if stored is not None:
        stored.cost = cost
        db.commit()
    if body.start:
        spawn_batch(batch.id)
    stored_batch = db.get(MonitorBatch, batch.id)
    return _batch_out(stored_batch, merchant_name=_merchant_name(db, stored_batch.merchant_id)) if stored_batch else {}


@router.post("/batches/estimate")
def estimate_batch(body: EstimateIn, db: Session = Depends(get_db)) -> dict:
    scope = _scope_from_estimate(body, db)
    if body.preview:
        return issue(db, scope)
    payload = {
        "runs": scope["runs"],
        "estimated_cny": scope.get("estimated_cny"),
        "cost_unknown": scope.get("cost_unknown", False),
        "budget_cny": settings.monitor_budget_cny,
        "max_runs": settings.monitor_max_runs_per_batch,
        "question_count": scope.get("question_count", 0),
        "repeats": scope.get("repeats", 1),
        "over_budget": bool(scope.get("estimated_cny") is not None and scope["estimated_cny"] > settings.monitor_budget_cny),
        "over_runs": scope["runs"] > settings.monitor_max_runs_per_batch,
        "note": scope.get("cost_note", ""),
        "live": scope.get("live_platforms", []),
        "offline_control": [p for p in scope.get("platforms", []) if p not in scope.get("live_platforms", [])],
        "merchant_name": scope.get("merchant_name"),
        "version_label": scope.get("version_label"),
        "web_search_enabled": scope.get("web_search_enabled"),
        "trial": scope.get("trial", False),
        "version_id": scope.get("version_id"),
        "bank_version_id": scope.get("bank_version_id"),
    }
    return payload


@router.post("/batches/{batch_id}/run")
def run_saved_batch(batch_id: str, body: PaidConfirmIn | None = None, db: Session = Depends(get_db)) -> dict:
    body = body or PaidConfirmIn()
    batch = db.get(MonitorBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="批次不存在。")
    if batch.status not in {"queued", "cancelled", "failed"}:
        raise HTTPException(status_code=409, detail="当前批次不能开始运行。")
    scope = build_run_scope(db, batch_id)
    if body.preview:
        return issue(db, scope)
    if scope.get("live_platforms"):
        consume(db, scope, confirmed=body.confirmed is True, token=body.confirmation_token)
        db.commit()
    spawn_batch(batch.id)
    return _batch_out(batch, merchant_name=_merchant_name(db, batch.merchant_id))


@router.get("/batches")
def list_batches(merchant_id: str = "", db: Session = Depends(get_db)) -> list[dict]:
    statement = select(MonitorBatch).order_by(MonitorBatch.created_at.desc())
    if merchant_id:
        statement = statement.where(MonitorBatch.merchant_id == merchant_id)
    rows = list(db.scalars(statement).all())
    names: dict[str, str] = {}
    if rows:
        ids = {row.merchant_id for row in rows}
        names = {item.id: item.name for item in db.scalars(select(Merchant).where(Merchant.id.in_(ids))).all()}
    return [_batch_out(row, merchant_name=names.get(row.merchant_id, "")) for row in rows]


@router.get("/batches/{batch_id}")
def get_batch(batch_id: str, db: Session = Depends(get_db)) -> dict:
    batch = db.get(MonitorBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="批次不存在。")
    runs = [_run_out(row) for row in db.scalars(select(MonitorRun).where(MonitorRun.batch_id == batch_id).order_by(MonitorRun.created_at))]
    payload = _batch_out(batch, merchant_name=_merchant_name(db, batch.merchant_id))
    payload["runs"] = runs
    payload["label"] = "批次监测"
    payload["metrics"] = summarize(
        runs,
        scope={"label": "批次监测", "merchant_id": batch.merchant_id, "batch_id": batch.id, "merchant_scope": "single"},
    )
    return payload


@router.post("/batches/{batch_id}/cancel")
def cancel_batch(batch_id: str, db: Session = Depends(get_db)) -> dict:
    batch = db.get(MonitorBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="批次不存在。")
    request_cancel(batch_id)
    if batch.status in {"queued", "running"}:
        batch.current_step = "正在取消"
        cost = dict(batch.cost or {})
        runtime = dict(cost.get("runtime") or {})
        runtime["cancel_billing_warning"] = "已停止派发。进行中的请求会尽量中止；已经发出的调用可能仍计费。"
        cost["runtime"] = runtime
        batch.cost = cost
        db.commit()
    payload = _batch_out(batch, merchant_name=_merchant_name(db, batch.merchant_id))
    payload["cancel_warning"] = "已停止派发。进行中的请求会尽量中止；已经发出的调用可能仍计费。"
    return payload


@router.post("/batches/{batch_id}/retry")
def retry_batch(batch_id: str, body: PaidConfirmIn | None = None, db: Session = Depends(get_db)) -> dict:
    body = body or PaidConfirmIn()
    batch = db.get(MonitorBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="批次不存在。")
    scope = build_retry_scope(db, batch_id)
    if body.preview:
        return issue(db, scope)
    if scope.get("live_platforms"):
        consume(db, scope, confirmed=body.confirmed is True, token=body.confirmation_token)
        db.commit()
    runs = list(db.scalars(select(MonitorRun).where(MonitorRun.batch_id == batch_id)))
    reset = 0
    for run in runs:
        if run.status != "failed":
            continue
        run.status = "queued"
        run.answer = ""
        run.error_message = ""
        run.error_code = ""
        run.request_id = ""
        run.http_status = None
        evidence = run.evidence or {}
        run.evidence = {key: evidence[key] for key in ("family", "eval_kind", "question_snapshot") if key in evidence}
        reset += 1
    if reset == 0:
        raise HTTPException(status_code=409, detail="没有失败项可重试。成功结果不会重新调用。")
    batch.status = "queued"
    batch.done = sum(1 for run in runs if run.status == "succeeded")
    batch.error_message = ""
    batch.current_step = "排队中"
    batch.finished_at = None
    db.commit()
    spawn_batch(batch.id)
    payload = _batch_out(batch, merchant_name=_merchant_name(db, batch.merchant_id))
    payload["retried"] = reset
    return payload


@router.get("/batches/{batch_id}/reuse")
def batch_reuse_hint(batch_id: str, db: Session = Depends(get_db)) -> dict:
    batch = db.get(MonitorBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="批次不存在。")
    runs = list(db.scalars(select(MonitorRun).where(MonitorRun.batch_id == batch_id)))
    succeeded = sum(1 for item in runs if item.status == "succeeded")
    scope = (batch.cost or {}).get("confirmation_scope") or {}
    return {
        "batch_id": batch_id,
        "merchant_id": batch.merchant_id,
        "succeeded_runs": succeeded,
        "total_runs": len(runs),
        "view_only": True,
        "counts_as_new_sample": False,
        "note": "查看或导出本批历史结果不产生新监测，也不会计入新的独立实验样本。只有确认并执行 run/retry 才会发起新的付费调用。",
        "version_label": scope.get("version_label"),
        "version_id": scope.get("version_id") or batch.bank_version_id,
        "confirmation_scope": scope,
    }


@router.get("/runs")
def list_runs(merchant_id: str = "", batch_id: str = "", db: Session = Depends(get_db)) -> list[dict]:
    statement = select(MonitorRun).order_by(MonitorRun.created_at.desc())
    if merchant_id:
        statement = statement.where(MonitorRun.merchant_id == merchant_id)
    if batch_id:
        statement = statement.where(MonitorRun.batch_id == batch_id)
    return [_run_out(row) for row in db.scalars(statement).all()]


def _filter_runs(
    db: Session,
    *,
    merchant_id: str = "",
    batch_id: str = "",
    platform: str = "",
    family: str = "",
    since: str = "",
):
    statement = select(MonitorRun)
    if merchant_id:
        statement = statement.where(MonitorRun.merchant_id == merchant_id)
    if batch_id:
        statement = statement.where(MonitorRun.batch_id == batch_id)
    if platform:
        statement = statement.where(MonitorRun.platform == platform)
    if since:
        try:
            stamp = datetime.fromisoformat(since.replace("Z", "+00:00"))
            statement = statement.where(MonitorRun.created_at >= stamp)
        except ValueError:
            pass
    rows = [_run_out(row) for row in db.scalars(statement).all()]
    annotate_run_dicts(db, rows)
    if family:
        rows = [row for row in rows if row.get("family") == family]
    return rows


@router.get("/metrics")
def metrics(merchant_id: str = "", db: Session = Depends(get_db)) -> dict:
    runs = _filter_runs(db, merchant_id=merchant_id)
    scope = {
        "label": "历史累计监测",
        "merchant_id": merchant_id or None,
        "merchant_scope": "single" if merchant_id else "all",
        "valid_n_note": "valid_n 仅 succeeded 且 web_search=true",
    }
    payload = summarize(runs, scope=scope)
    payload["eval_kinds"] = summarize_eval_kinds(runs)
    payload["empty"] = payload.get("empty", payload["valid_n"] == 0)
    payload["label"] = "历史累计监测"
    return payload


@router.get("/charts")
def charts(
    merchant_id: str = "",
    batch_id: str = "",
    platform: str = "",
    family: str = "",
    since: str = "",
    db: Session = Depends(get_db),
) -> dict:
    runs = _filter_runs(db, merchant_id=merchant_id, batch_id=batch_id, platform=platform, family=family, since=since)
    payload = chart_payload(runs, merchant_scoped=bool(merchant_id))
    payload["eval_kinds"] = summarize_eval_kinds(runs)
    payload["scope"] = {
        "label": "历史累计监测" if not batch_id else "指定批次",
        "merchant_id": merchant_id or None,
        "batch_id": batch_id or None,
        "platform": platform or None,
        "family": family or None,
        "merchant_scope": "single" if merchant_id else "all",
    }
    return payload


@router.post("/recompute")
def recompute(merchant_id: str, db: Session = Depends(get_db)) -> dict:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    result = recompute_merchant_runs(db, merchant)
    runs = _filter_runs(db, merchant_id=merchant_id)
    result["metrics"] = summarize(runs, scope={"label": "历史累计监测", "merchant_id": merchant_id, "merchant_scope": "single"})
    return result


@router.get("/overview")
def overview(merchant_id: str = "", db: Session = Depends(get_db)) -> dict:
    metrics_body = metrics(merchant_id, db)
    batches = list_batches(merchant_id, db)[:8]
    latest = None
    if batches:
        latest_row = db.get(MonitorBatch, batches[0]["id"])
        if latest_row is not None and (not merchant_id or latest_row.merchant_id == merchant_id):
            latest_runs = [_run_out(row) for row in db.scalars(select(MonitorRun).where(MonitorRun.batch_id == latest_row.id))]
            annotate_run_dicts(db, latest_runs)
            latest_metrics = summarize(
                latest_runs,
                scope={
                    "label": "最新批次监测",
                    "merchant_id": latest_row.merchant_id,
                    "batch_id": latest_row.id,
                    "merchant_scope": "single",
                },
            )
            latest_metrics["eval_kinds"] = summarize_eval_kinds(latest_runs)
            latest = {
                **_batch_out(latest_row, merchant_name=_merchant_name(db, latest_row.merchant_id)),
                "runs": latest_runs,
                "metrics": latest_metrics,
            }
    scoped_runs = _filter_runs(db, merchant_id=merchant_id)
    comparability = comparability_report((r for r in scoped_runs if r.get("web_search")), merchant_scoped=bool(merchant_id))
    confirmed = None
    if merchant_id:
        version = load_confirmed_version(db, merchant_id)
        if version is not None:
            confirmed = version_out(version)
    return {
        "metrics": metrics_body,
        "historical": {"label": "历史累计监测", "metrics": metrics_body, "valid_n": metrics_body.get("valid_n")},
        "latest_batch": latest,
        "batches": batches,
        "platforms": describe_platforms(),
        "comparability": comparability,
        "confirmed_bank": confirmed,
        "confirmed_question_ids": confirmed_question_ids(db, merchant_id) if merchant_id else [],
    }


class ExperimentIn(BaseModel):
    merchant_id: UUID | None = None
    name: str = Field(max_length=80)
    question_version: str = ""
    model: str = ""
    params: dict = Field(default_factory=dict)


@router.post("/experiments", status_code=201)
def create_experiment(body: ExperimentIn, db: Session = Depends(get_db)) -> dict:
    experiment = MonitorExperiment(
        merchant_id=str(body.merchant_id) if body.merchant_id else None,
        name=body.name.strip(),
        question_version=body.question_version.strip(),
        model=body.model.strip(),
        params=body.params,
    )
    if not experiment.name:
        raise HTTPException(status_code=422, detail="请填写实验名称。")
    db.add(experiment)
    db.commit()
    db.refresh(experiment)
    return {
        "id": experiment.id,
        "merchant_id": experiment.merchant_id,
        "name": experiment.name,
        "question_version": experiment.question_version,
        "model": experiment.model,
        "params": experiment.params,
        "created_at": experiment.created_at.isoformat() if experiment.created_at else "",
    }


@router.get("/experiments")
def list_experiments(db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(MonitorExperiment).order_by(MonitorExperiment.created_at.desc()))
    return [
        {
            "id": row.id,
            "merchant_id": row.merchant_id,
            "name": row.name,
            "question_version": row.question_version,
            "model": row.model,
            "params": row.params,
            "created_at": row.created_at.isoformat() if row.created_at else "",
        }
        for row in rows
    ]


@router.get("/export")
def export_runs(fmt: str = "json", merchant_id: str = "", experiment_id: str = "", db: Session = Depends(get_db)):
    statement = select(MonitorRun).order_by(MonitorRun.created_at)
    if merchant_id:
        statement = statement.where(MonitorRun.merchant_id == merchant_id)
    if experiment_id:
        batch_ids = select(MonitorBatch.id).where(MonitorBatch.experiment_id == experiment_id)
        statement = statement.where(MonitorRun.batch_id.in_(batch_ids))
    rows = [_run_out(row) for row in db.scalars(statement).all()]
    if fmt == "csv":
        buffer = io.StringIO()
        writer = csv.DictWriter(
            buffer,
            fieldnames=[
                "id",
                "batch_id",
                "prompt_text",
                "platform",
                "model",
                "kind",
                "web_search",
                "status",
                "mention",
                "positive",
                "negative",
                "cited",
                "rank",
                "latency_ms",
                "search_requested",
                "search_executed",
                "search_call_count",
                "created_at",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in writer.fieldnames})
        return PlainTextResponse(buffer.getvalue(), media_type="text/csv")
    return {"runs": rows, "metrics": summarize(rows), "compare": paired_compare(rows)}


@router.get("/compare")
def compare_platforms(
    merchant_id: str = "",
    batch_id: str = "",
    left: str = "qwen-web-search",
    right: str = "doubao-web-search",
    db: Session = Depends(get_db),
) -> dict:
    runs = _filter_runs(db, merchant_id=merchant_id, batch_id=batch_id)
    payload = paired_compare(runs, left=left, right=right)
    payload["scope"] = {"merchant_id": merchant_id or None, "batch_id": batch_id or None}
    return payload
