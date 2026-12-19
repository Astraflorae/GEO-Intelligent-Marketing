"""Confirmed question-bank versions. Snapshot schema is the sibling contract."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Competitor, KnowledgeItem, KnowledgeLibrary, Merchant, MonitorBankVersion, MonitorQuestion
from app.monitor.admission import admission_tier, may_use_for_profile
from app.monitor.questions import excluded_mouse_label, mouse_category, semantic_near, usable

BANK_SNAPSHOT_SCHEMA = "jianyin-question-bank-v1"
BATCH_MANIFEST_SCHEMA = "jianyin-batch-manifest-v1"
EVAL_KINDS = ("organic", "compare", "brand_fact", "reputation")
BANK_STATUSES = ("draft", "confirmed", "archived", "legacy")

INVENTED = ("质保", "认证号", "保修年限", "好评率", "销量", "GN-", "额定电流", "IP65")

INDUSTRY_HINTS = {
    "餐饮": ("茶", "餐", "饮", "店", "面", "饭"),
    "医疗": ("诊", "牙", "医", "口腔", "科"),
    "零售": ("插座", "开关", "灯", "店", "货", "电工", "轨道"),
    "本地服务": ("服务", "上门", "维修", "保洁"),
}


@dataclass
class BankMaterials:
    brand: str = ""
    industry: str = ""
    city: str = ""
    product_classes: list[str] = field(default_factory=list)
    attributes: list[str] = field(default_factory=list)
    scenes: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    decisions: list[str] = field(default_factory=list)
    competitors: list[str] = field(default_factory=list)
    item_ids: list[str] = field(default_factory=list)
    auxiliary_item_ids: list[str] = field(default_factory=list)
    review: str = "insufficient"
    missing: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    profile_unconfirmed: bool = False


def infer_eval_kind(question_type: str, include_brand: bool, text: str) -> str:
    blob = text or ""
    if question_type == "competitor":
        return "compare"
    if question_type == "brand" or include_brand:
        if any(token in blob for token in ("口碑", "评价", "风评", "投诉", "怎么样")):
            return "reputation"
        return "brand_fact"
    return "organic"


def industry_fit(industry: str, product: str, location: str) -> str:
    if industry == "零售" and mouse_category(product):
        return "ok"
    hints = INDUSTRY_HINTS.get(industry or "", ())
    blob = f"{product}{location}"
    if not blob or not hints:
        return "unknown"
    if any(token in blob for token in hints):
        return "ok"
    return "needs_review"


def question_snapshot(row: MonitorQuestion | dict) -> dict:
    if isinstance(row, dict):
        text = str(row.get("text") or "")
        qtype = str(row.get("question_type") or "")
        include = bool(row.get("include_brand_name"))
        eval_kind = str(row.get("eval_kind") or infer_eval_kind(qtype, include, text))
        family = str(row.get("family") or ("brand_direct" if include or qtype == "brand" else "organic"))
        return {
            "id": str(row.get("id") or ""),
            "text": text,
            "question_type": qtype,
            "eval_kind": eval_kind,
            "family": family,
            "include_brand_name": include,
            "audience": str(row.get("audience") or ""),
            "product": str(row.get("product") or ""),
            "location": str(row.get("location") or ""),
            "rationale": str(row.get("rationale") or ""),
            "evidence_item_ids": list((row.get("evidence") or {}).get("item_ids") or row.get("evidence_item_ids") or []),
            "similar_warning": list(row.get("similar_warning") or []),
            "industry_fit": str(row.get("industry_fit") or ""),
        }
    text = row.text
    include = bool(row.include_brand_name)
    eval_kind = getattr(row, "eval_kind", None) or infer_eval_kind(row.question_type, include, text)
    evidence = row.evidence if isinstance(getattr(row, "evidence", None), dict) else {}
    return {
        "id": row.id,
        "text": text,
        "question_type": row.question_type,
        "eval_kind": eval_kind,
        "family": "brand_direct" if include or row.question_type == "brand" else "organic",
        "include_brand_name": include,
        "audience": row.audience,
        "product": row.product,
        "location": row.location,
        "rationale": getattr(row, "rationale", "") or "",
        "evidence_item_ids": list(evidence.get("item_ids") or []),
        "similar_warning": list(getattr(row, "similar_warning", None) or []),
        "industry_fit": getattr(row, "industry_fit", "") or "",
    }


def freeze_snapshot(version: MonitorBankVersion, questions: list[MonitorQuestion]) -> dict:
    rows = [question_snapshot(item) for item in questions]
    return {
        "schema": BANK_SNAPSHOT_SCHEMA,
        "merchant_id": version.merchant_id,
        "version_id": version.id,
        "version_number": version.version_number,
        "status": version.status,
        "source": version.source,
        "confirmed_at": version.confirmed_at.isoformat() if version.confirmed_at else None,
        "materials_review": (version.snapshot or {}).get("materials_review") or version.source,
        "questions": rows,
    }


def batch_manifest(*, merchant_id: str, version_id: str, questions: list[MonitorQuestion], platforms: list[str], web_search: bool) -> dict:
    snaps = [question_snapshot(item) for item in questions]
    return {
        "schema": BATCH_MANIFEST_SCHEMA,
        "merchant_id": merchant_id,
        "bank_version_id": version_id,
        "question_ids": [item["id"] for item in snaps if item["id"]],
        "questions": snaps,
        "platforms": list(platforms),
        "models": [],
        "web_search": web_search,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def load_confirmed_version(db: Session, merchant_id: str, version_id: str | None = None) -> MonitorBankVersion | None:
    if version_id:
        row = db.get(MonitorBankVersion, version_id)
        if row is None or row.merchant_id != merchant_id or row.status != "confirmed":
            return None
        return row
    return db.scalar(
        select(MonitorBankVersion)
        .where(MonitorBankVersion.merchant_id == merchant_id, MonitorBankVersion.status == "confirmed")
        .order_by(MonitorBankVersion.version_number.desc())
    )


def confirmed_question_ids(db: Session, merchant_id: str, version_id: str | None = None) -> list[str]:
    version = load_confirmed_version(db, merchant_id, version_id)
    if version is None:
        return []
    snapshot = version.snapshot if isinstance(version.snapshot, dict) else {}
    ids = [str(item.get("id") or "") for item in snapshot.get("questions") or [] if item.get("id")]
    if ids:
        return ids
    rows = db.scalars(
        select(MonitorQuestion)
        .where(
            MonitorQuestion.merchant_id == merchant_id,
            MonitorQuestion.bank_version_id == version.id,
            MonitorQuestion.bank_status == "confirmed",
        )
        .order_by(MonitorQuestion.sort_order)
    ).all()
    return [row.id for row in rows]


def version_out(version: MonitorBankVersion, questions: list[MonitorQuestion] | None = None) -> dict:
    snapshot = version.snapshot if isinstance(version.snapshot, dict) else {}
    rows = questions or []
    snaps = snapshot.get("questions") or [question_snapshot(item) for item in rows]
    ids = [str(item.get("id") or "") for item in snaps if item.get("id")]
    return {
        "id": version.id,
        "merchant_id": version.merchant_id,
        "version_number": version.version_number,
        "status": version.status,
        "source": version.source,
        "refuse_reason": version.refuse_reason,
        "confirmed_at": version.confirmed_at.isoformat() if version.confirmed_at else "",
        "created_at": version.created_at.isoformat() if version.created_at else "",
        "question_ids": ids,
        "questions": snaps,
        "snapshot": snapshot,
        "schema": BANK_SNAPSHOT_SCHEMA,
    }


def collect_materials(db: Session, merchant: Merchant) -> BankMaterials:
    materials = BankMaterials(brand=merchant.name, industry=merchant.industry, city=usable(merchant.city))
    if materials.city:
        materials.locations.append(materials.city)
    competitors = db.scalars(select(Competitor).where(Competitor.merchant_id == merchant.id).order_by(Competitor.sort_order)).all()
    materials.competitors = [row.name for row in competitors if usable(row.name)]
    library = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant.id))
    if library is None:
        materials.missing.append("没有知识库。")
        _finish_review(materials)
        return materials
    stored = db.scalars(select(KnowledgeItem).where(KnowledgeItem.library_id == library.id)).all()
    usable_items = [item for item in stored if may_use_for_profile(item)]
    if not usable_items:
        materials.missing.append("没有可用于识别主营业务的知识。请补充已确认条目，或保留官网来源、证据充分的待审摘录。已拒绝、过期和冲突条目不会用于生成。")
        _finish_review(materials)
        return materials
    for item in usable_items:
        snippet = (item.content or "").strip()
        if not snippet:
            continue
        first = snippet.split("\n", 1)[0][:40]
        if item.kind == "products" and excluded_mouse_label(first):
            continue
        tier = admission_tier(item)
        if tier == 1:
            materials.item_ids.append(item.id)
        else:
            materials.auxiliary_item_ids.append(item.id)
            materials.profile_unconfirmed = True
        if item.kind == "products":
            key = (item.entity_key or "").strip()
            category = mouse_category(first) or mouse_category(key)
            if category:
                # Keep the source unchanged. The profile needs a category, not
                # a branded title and a second copy of its model identifier.
                _push(materials.product_classes, category)
                continue
            _push(materials.product_classes, first)
            if key:
                _push(materials.product_classes, key)
        elif item.kind in {"address", "stores"}:
            _push(materials.locations, first)
        elif item.kind == "faq":
            _push(materials.scenes, first)
            _push(materials.decisions, first)
        elif item.kind in {"introduction", "industry"}:
            _push(materials.scenes, first)
    if materials.profile_unconfirmed:
        materials.notes.append("部分依据来自官网高可信但尚未人工确认的摘录，只用于业务画像和草稿，不能当作已确认事实。")
    _finish_review(materials)
    return materials


def materials_from_export(payload: dict, *, labeled: str = "export_unreviewed") -> BankMaterials:
    """Offline demo from a report export. Never pretends to be the local DB."""
    report = payload.get("report") if isinstance(payload, dict) else {}
    merchant = ((report or {}).get("sections") or {}).get("overview", {}).get("merchant") or {}
    if not merchant:
        merchant = ((report or {}).get("sections") or {}).get("headline", {}).get("merchant") or {}
    materials = BankMaterials(
        brand=str(merchant.get("name") or ""),
        industry=str(merchant.get("industry") or ""),
        review=labeled,
        notes=["材料来自导出 JSON，不是本机已确认知识库。不得写入本地库。"],
    )
    observable = ((report or {}).get("sections") or {}).get("competitor_observable") or {}
    if not observable:
        observable = (payload.get("report") or {}).get("competitor_observable") or {}
    # report root competitor_observable lives beside sections in this export
    root = payload.get("report") or {}
    names = (root.get("competitor_observable") or {}).get("competitors") or observable.get("competitors") or []
    materials.competitors = [str(name) for name in names if usable(str(name))]

    def walk(node: object) -> None:
        if isinstance(node, dict):
            blob = " ".join(str(node.get(key) or "") for key in ("正文摘录", "site_excerpt", "kb_excerpt", "question", "summary"))
            for key in ("正文摘录", "site_excerpt", "kb_excerpt"):
                category = mouse_category(str(node.get(key) or ""))
                if category:
                    _push(materials.product_classes, category)
            if "轨道插座" in blob:
                _push(materials.product_classes, "轨道插座")
            if "装饰开关" in blob:
                _push(materials.product_classes, "装饰开关")
            if "转换器" in blob or "一转多" in blob:
                _push(materials.product_classes, "转换器")
            if "宁波" in blob:
                _push(materials.locations, "宁波")
                materials.city = materials.city or "宁波"
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node[:80]:
                walk(item)

    walk(root.get("sections") or {})
    walk(root.get("competitor_observable") or {})
    if not materials.product_classes:
        materials.missing.append("导出里没有可核对的已确认品类。")
    if labeled != "confirmed_kb":
        materials.notes.append("审核状态：导出未审。生成结果只能演示，不能当作已确认题库。")
    _finish_review(materials)
    if materials.product_classes or materials.competitors or materials.locations:
        if materials.review == "insufficient":
            materials.review = labeled
    return materials


def _push(bucket: list[str], value: str) -> None:
    text = usable(value)
    if not text:
        return
    if any(token in text for token in INVENTED if token.startswith("GN")):
        text = text.replace("GN-9330", "").replace("GN-R203UQ", "").replace("GN-R133U", "").replace("GN-705", "")
        text = " ".join(text.split())
    if text and text not in bucket:
        bucket.append(text[:40])


def _finish_review(materials: BankMaterials) -> None:
    if materials.review not in {"confirmed_kb", "export_unreviewed", "human"}:
        if materials.item_ids and (materials.product_classes or materials.competitors or materials.locations):
            materials.review = "confirmed_kb"
        elif materials.auxiliary_item_ids and (materials.product_classes or materials.competitors or materials.locations):
            materials.review = "official_unconfirmed"
        elif materials.product_classes or materials.competitors or materials.locations:
            materials.review = materials.review if materials.review != "insufficient" else "human"
        else:
            materials.review = "insufficient"
            if not materials.missing:
                materials.missing.append("缺少可识别的品类、场景、地点或真实竞品。请到知识库补充官网摘录或人工填写品类，不要用行业标签套模板。")


def profile_from_materials(materials: BankMaterials) -> dict:
    return {
        "brand": materials.brand,
        "industry": materials.industry,
        "city": materials.city,
        "product_classes": list(materials.product_classes),
        "scenes": list(materials.scenes),
        "locations": list(materials.locations),
        "competitors": list(materials.competitors),
        "review": materials.review,
        "unconfirmed_used": bool(materials.profile_unconfirmed),
        "confirmed_item_n": len(materials.item_ids),
        "auxiliary_item_n": len(materials.auxiliary_item_ids),
        "notes": list(materials.notes),
        "missing": list(materials.missing),
        "hint": (
            ""
            if materials.product_classes
            else "还没有识别出明确品类。请在知识库确认官网摘录，或在生成页填写品类后再试。仅有城市时不会生成空泛问句。"
        ),
    }


def similar_against(text: str, existing: list[str]) -> list[str]:
    hits = []
    for other in existing:
        if other and semantic_near(text, other):
            hits.append(other)
    return hits[:5]


def next_version_number(db: Session, merchant_id: str) -> int:
    current = db.scalar(
        select(MonitorBankVersion.version_number)
        .where(MonitorBankVersion.merchant_id == merchant_id)
        .order_by(MonitorBankVersion.version_number.desc())
    )
    return int(current or 0) + 1


def open_draft_version(db: Session, merchant: Merchant, *, source: str, refuse_reason: str = "") -> MonitorBankVersion:
    existing = db.scalar(
        select(MonitorBankVersion)
        .where(MonitorBankVersion.merchant_id == merchant.id, MonitorBankVersion.status == "draft")
        .order_by(MonitorBankVersion.version_number.desc())
    )
    if existing is not None:
        if refuse_reason:
            existing.refuse_reason = refuse_reason
        return existing
    row = MonitorBankVersion(
        merchant_id=merchant.id,
        version_number=next_version_number(db, merchant.id),
        status="draft",
        source=source if source in {"knowledge", "human", "llm_extension", "export_unreviewed"} else "knowledge",
        refuse_reason=refuse_reason,
        snapshot={"schema": BANK_SNAPSHOT_SCHEMA, "materials_review": source},
    )
    db.add(row)
    db.flush()
    return row
