from datetime import datetime
from uuid import uuid4

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, SmallInteger, String, Text, UniqueConstraint, Uuid, func, text
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

INDUSTRIES = ("餐饮", "医疗", "零售", "本地服务")


class Base(DeclarativeBase):
    pass


class Merchant(Base):
    __tablename__ = "merchants"
    __table_args__ = (
        CheckConstraint(
            "industry in ('餐饮', '医疗', '零售', '本地服务')",
            name="ck_merchants_industry",
        ),
        CheckConstraint("site ~ '^https?://.+'", name="ck_merchants_site"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    site: Mapped[str] = mapped_column(String(300), nullable=False)
    industry: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(40), nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    competitors: Mapped[list["Competitor"]] = relationship(
        back_populates="merchant",
        cascade="all, delete-orphan",
        order_by="Competitor.sort_order",
    )
    tasks: Mapped[list["MonitoringTask"]] = relationship(back_populates="merchant")
    reports: Mapped[list["DiagnosisReport"]] = relationship(back_populates="merchant")
    library: Mapped["KnowledgeLibrary | None"] = relationship(back_populates="merchant")
    aliases: Mapped[list["BrandAlias"]] = relationship(
        back_populates="merchant",
        cascade="all, delete-orphan",
        order_by="BrandAlias.sort_order",
    )
    monitor_questions: Mapped[list["MonitorQuestion"]] = relationship(back_populates="merchant")
    bank_versions: Mapped[list["MonitorBankVersion"]] = relationship(back_populates="merchant")
    degeo_runs: Mapped[list["DegeoRun"]] = relationship(back_populates="merchant")
    degeo_jobs: Mapped[list["DegeoJob"]] = relationship(back_populates="merchant")
    degeo_tasks: Mapped[list["DegeoTask"]] = relationship(back_populates="merchant")


class Competitor(Base):
    __tablename__ = "competitors"
    __table_args__ = (
        UniqueConstraint("merchant_id", "name", name="uq_competitors_merchant_name"),
        UniqueConstraint("merchant_id", "sort_order", name="uq_competitors_merchant_order"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    merchant: Mapped[Merchant] = relationship(back_populates="competitors")


class MonitoringTask(Base):
    __tablename__ = "monitoring_tasks"
    __table_args__ = (CheckConstraint("status in ('configured')", name="ck_monitoring_tasks_status"),)

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="RESTRICT"), nullable=False, index=True)
    task_name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="configured", index=True)
    description: Mapped[str] = mapped_column(String(400), nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    merchant: Mapped[Merchant] = relationship(back_populates="tasks")
    prompts: Mapped[list["MonitoringPrompt"]] = relationship(
        back_populates="task",
        cascade="all, delete-orphan",
        order_by="MonitoringPrompt.sort_order",
    )
    platforms: Mapped[list["MonitoringPlatform"]] = relationship(
        back_populates="task",
        cascade="all, delete-orphan",
        order_by="MonitoringPlatform.sort_order",
    )
    questions: Mapped[list["MonitorQuestion"]] = relationship(
        back_populates="task",
        cascade="all, delete-orphan",
        order_by="MonitorQuestion.sort_order",
    )


class MonitoringPrompt(Base):
    __tablename__ = "monitoring_prompts"
    __table_args__ = (UniqueConstraint("task_id", "sort_order", name="uq_monitoring_prompts_order"),)

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    task_id: Mapped[str] = mapped_column(ForeignKey("monitoring_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    prompt_text: Mapped[str] = mapped_column(String(300), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    task: Mapped[MonitoringTask] = relationship(back_populates="prompts")


class MonitoringPlatform(Base):
    __tablename__ = "monitoring_platforms"
    __table_args__ = (
        UniqueConstraint("task_id", "platform_name", name="uq_monitoring_platforms_name"),
        UniqueConstraint("task_id", "sort_order", name="uq_monitoring_platforms_order"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    task_id: Mapped[str] = mapped_column(ForeignKey("monitoring_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    platform_name: Mapped[str] = mapped_column(String(40), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    task: Mapped[MonitoringTask] = relationship(back_populates="platforms")


QUESTION_TYPES = ("brand", "industry_rec", "geo_rec", "product_rec", "competitor", "decision")
EVAL_KINDS = ("organic", "compare", "brand_fact", "reputation")
BANK_STATUSES = ("draft", "confirmed", "archived", "legacy")
RUN_STATUSES = ("queued", "running", "succeeded", "failed", "unconfigured", "cancelled")
BATCH_STATUSES = ("queued", "running", "completed", "cancelled", "failed")


class BrandAlias(Base):
    __tablename__ = "brand_aliases"
    __table_args__ = (UniqueConstraint("merchant_id", "alias", name="uq_brand_aliases_alias"),)

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True)
    alias: Mapped[str] = mapped_column(String(80), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    merchant: Mapped[Merchant] = relationship(back_populates="aliases")


class MonitorBankVersion(Base):
    __tablename__ = "monitor_bank_versions"
    __table_args__ = (
        UniqueConstraint("merchant_id", "version_number", name="uq_monitor_bank_versions_merchant_n"),
        CheckConstraint("status in ('draft', 'confirmed', 'archived')", name="ck_monitor_bank_versions_status"),
        CheckConstraint("source in ('knowledge', 'human', 'llm_extension', 'export_unreviewed')", name="ck_monitor_bank_versions_source"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="draft", index=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False, server_default="knowledge")
    refuse_reason: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    merchant: Mapped[Merchant] = relationship(back_populates="bank_versions")
    questions: Mapped[list["MonitorQuestion"]] = relationship(back_populates="bank_version")


class MonitorQuestion(Base):
    __tablename__ = "monitor_questions"
    __table_args__ = (
        CheckConstraint(
            "question_type in ('brand', 'industry_rec', 'geo_rec', 'product_rec', 'competitor', 'decision')",
            name="ck_monitor_questions_type",
        ),
        CheckConstraint(
            "eval_kind in ('organic', 'compare', 'brand_fact', 'reputation')",
            name="ck_monitor_questions_eval_kind",
        ),
        CheckConstraint(
            "bank_status in ('draft', 'confirmed', 'archived', 'legacy')",
            name="ck_monitor_questions_bank_status",
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("monitoring_tasks.id", ondelete="CASCADE"), nullable=True, index=True)
    question_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    text: Mapped[str] = mapped_column(String(400), nullable=False)
    include_brand_name: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    audience: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    product: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    location: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    intent_p: Mapped[str] = mapped_column(String(8), nullable=False, server_default="")
    intent_q: Mapped[str] = mapped_column(String(8), nullable=False, server_default="")
    eval_kind: Mapped[str] = mapped_column(String(32), nullable=False, server_default="organic", index=True)
    bank_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="legacy", index=True)
    bank_version_id: Mapped[str | None] = mapped_column(ForeignKey("monitor_bank_versions.id", ondelete="SET NULL"), nullable=True, index=True)
    rationale: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    evidence: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=sql_text("'{}'::jsonb"))
    similar_warning: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=sql_text("'[]'::jsonb"))
    industry_fit: Mapped[str] = mapped_column(String(40), nullable=False, server_default="")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    merchant: Mapped[Merchant] = relationship(back_populates="monitor_questions")
    task: Mapped[MonitoringTask | None] = relationship(back_populates="questions")
    bank_version: Mapped[MonitorBankVersion | None] = relationship(back_populates="questions")


class MonitorExperiment(Base):
    __tablename__ = "monitor_experiments"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    merchant_id: Mapped[str | None] = mapped_column(ForeignKey("merchants.id", ondelete="SET NULL"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    question_version: Mapped[str] = mapped_column(String(40), nullable=False, server_default="")
    model: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    params: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    batches: Mapped[list["MonitorBatch"]] = relationship(back_populates="experiment")


class MonitorBatch(Base):
    __tablename__ = "monitor_batches"
    __table_args__ = (CheckConstraint("status in ('queued', 'running', 'completed', 'cancelled', 'failed')", name="ck_monitor_batches_status"),)

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("monitoring_tasks.id", ondelete="SET NULL"), nullable=True, index=True)
    experiment_id: Mapped[str | None] = mapped_column(ForeignKey("monitor_experiments.id", ondelete="SET NULL"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="queued", index=True)
    current_step: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    total: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    done: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error_message: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    bank_version_id: Mapped[str | None] = mapped_column(ForeignKey("monitor_bank_versions.id", ondelete="SET NULL"), nullable=True, index=True)
    question_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    cost: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    concurrency_mode: Mapped[str] = mapped_column(String(20), nullable=False, server_default="adaptive")
    concurrency_target: Mapped[int] = mapped_column(Integer, nullable=False, server_default="8")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    experiment: Mapped[MonitorExperiment | None] = relationship(back_populates="batches")
    runs: Mapped[list["MonitorRun"]] = relationship(back_populates="batch", cascade="all, delete-orphan")


class MonitorRun(Base):
    __tablename__ = "monitor_runs"
    __table_args__ = (CheckConstraint("status in ('queued', 'running', 'succeeded', 'failed', 'unconfigured', 'cancelled')", name="ck_monitor_runs_status"),)

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    batch_id: Mapped[str] = mapped_column(ForeignKey("monitor_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id: Mapped[str | None] = mapped_column(ForeignKey("monitor_questions.id", ondelete="SET NULL"), nullable=True, index=True)
    prompt_text: Mapped[str] = mapped_column(String(400), nullable=False)
    platform: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    model: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    kind: Mapped[str] = mapped_column(String(40), nullable=False, server_default="plain_llm")
    web_search: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="queued", index=True)
    answer: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    citations: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    search_sources: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    cited_urls: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    search_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    search_executed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    search_call_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    request_params: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    model_version: Mapped[str] = mapped_column(String(120), nullable=False, server_default="")
    evidence: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_cny: Mapped[float | None] = mapped_column(Float, nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[str] = mapped_column(String(120), nullable=False, server_default="")
    request_id: Mapped[str] = mapped_column(String(120), nullable=False, server_default="")
    error_message: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    batch: Mapped[MonitorBatch] = relationship(back_populates="runs")


class ClaimReview(Base):
    """One immutable human decision. Revisions are serialized on the parent run."""
    __tablename__ = "claim_reviews"
    __table_args__ = (UniqueConstraint("run_id", "revision", name="uq_claim_reviews_run_revision"),)

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    run_id: Mapped[str] = mapped_column(ForeignKey("monitor_runs.id", ondelete="CASCADE"), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    run_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    decision: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class MonitorHistoryLink(Base):
    __tablename__ = "monitor_history_links"
    __table_args__ = (
        UniqueConstraint("run_id", name="uq_monitor_history_links_run"),
        CheckConstraint(
            "reliability in ('preview', 'same_text', 'unmatched', 'conflict', 'confirmed', 'rolled_back')",
            name="ck_monitor_history_links_reliability",
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("monitor_runs.id", ondelete="CASCADE"), nullable=False)
    batch_id: Mapped[str | None] = mapped_column(ForeignKey("monitor_batches.id", ondelete="SET NULL"), nullable=True, index=True)
    question_id: Mapped[str | None] = mapped_column(ForeignKey("monitor_questions.id", ondelete="SET NULL"), nullable=True, index=True)
    reliability: Mapped[str] = mapped_column(String(20), nullable=False, server_default="unmatched", index=True)
    match_kind: Mapped[str] = mapped_column(String(40), nullable=False, server_default="")
    prompt_text: Mapped[str] = mapped_column(String(400), nullable=False, server_default="")
    platform: Mapped[str] = mapped_column(String(40), nullable=False, server_default="")
    model: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    reasons: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    candidate_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    audit: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DiagnosisReport(Base):
    __tablename__ = "diagnosis_reports"
    __table_args__ = (
        CheckConstraint("status in ('running', 'completed', 'failed')", name="ck_diagnosis_reports_status"),
        CheckConstraint("extract_mode in ('', 'static', 'rendered', 'render_failed')", name="ck_diagnosis_reports_extract_mode"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    merchant_id: Mapped[str | None] = mapped_column(ForeignKey("merchants.id", ondelete="RESTRICT"), nullable=True, index=True)
    requested_url: Mapped[str] = mapped_column(String(500), nullable=False)
    final_url: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="running", index=True)
    current_step: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    band: Mapped[str] = mapped_column(String(20), nullable=False, server_default="")
    band_label: Mapped[str] = mapped_column(String(20), nullable=False, server_default="")
    rule_version: Mapped[str] = mapped_column(String(40), nullable=False)
    extract_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="", server_default="")
    extract_evidence: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    summary: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    error_message: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    merchant: Mapped[Merchant | None] = relationship(back_populates="reports")
    checks: Mapped[list["DiagnosisCheck"]] = relationship(
        back_populates="report",
        cascade="all, delete-orphan",
        order_by="DiagnosisCheck.sort_order",
    )


class DiagnosisCheck(Base):
    __tablename__ = "diagnosis_checks"
    __table_args__ = (
        UniqueConstraint("report_id", "check_key", name="uq_diagnosis_checks_key"),
        UniqueConstraint("report_id", "sort_order", name="uq_diagnosis_checks_order"),
        CheckConstraint("status in ('pass', 'warn', 'fail', 'unable')", name="ck_diagnosis_checks_status"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    report_id: Mapped[str] = mapped_column(ForeignKey("diagnosis_reports.id", ondelete="CASCADE"), nullable=False, index=True)
    check_key: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    max_score: Mapped[int] = mapped_column(Integer, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    detail: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    suggestion: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    evidence: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    report: Mapped[DiagnosisReport] = relationship(back_populates="checks")


class KnowledgeLibrary(Base):
    __tablename__ = "knowledge_libraries"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="RESTRICT"), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    merchant: Mapped[Merchant] = relationship(back_populates="library")
    jobs: Mapped[list["CrawlJob"]] = relationship(back_populates="library")
    items: Mapped[list["KnowledgeItem"]] = relationship(back_populates="library")
    conflicts: Mapped[list["KnowledgeConflict"]] = relationship(back_populates="library")


class CrawlJob(Base):
    __tablename__ = "crawl_jobs"
    __table_args__ = (CheckConstraint("status in ('running', 'completed', 'failed', 'cancelled')", name="ck_crawl_jobs_status"),)

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    library_id: Mapped[str] = mapped_column(ForeignKey("knowledge_libraries.id", ondelete="CASCADE"), nullable=False, index=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="RESTRICT"), nullable=False, index=True)
    requested_url: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="running", index=True)
    current_step: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    pages_found: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    pages_done: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    pages_wait: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    pages_running: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    pages_ok: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    pages_fail: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    pages_skipped: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    current_url: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    current_stage: Mapped[str] = mapped_column(String(40), nullable=False, server_default="")
    concurrency_mode: Mapped[str] = mapped_column(String(20), nullable=False, server_default="adaptive")
    concurrency_limit: Mapped[int] = mapped_column(Integer, nullable=False, server_default="4")
    elapsed_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    eta_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    items_written: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    timings: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    error_message: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    library: Mapped[KnowledgeLibrary] = relationship(back_populates="jobs")
    pages: Mapped[list["CrawledPage"]] = relationship(back_populates="job", cascade="all, delete-orphan", order_by="CrawledPage.created_at")


class CrawledPage(Base):
    __tablename__ = "crawled_pages"
    __table_args__ = (
        UniqueConstraint("job_id", "url", name="uq_crawled_pages_job_url"),
        CheckConstraint("status in ('ok', 'failed')", name="ck_crawled_pages_status"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    job_id: Mapped[str] = mapped_column(ForeignKey("crawl_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    final_url: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    redirect_chain: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    title: Mapped[str] = mapped_column(String(200), nullable=False, server_default="")
    summary: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error_message: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    extract_mode: Mapped[str] = mapped_column(String(20), nullable=False, server_default="")
    depth: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, server_default="")
    stage: Mapped[str] = mapped_column(String(40), nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    job: Mapped[CrawlJob] = relationship(back_populates="pages")


class KnowledgeItem(Base):
    __tablename__ = "knowledge_items"
    __table_args__ = (
        CheckConstraint(
            "kind in ('brand_name', 'introduction', 'industry', 'history', 'products', 'stores', 'hours', 'contact', 'address', 'faq')",
            name="ck_knowledge_items_kind",
        ),
        CheckConstraint("review_status in ('pending', 'confirmed', 'rejected', 'needs_review')", name="ck_knowledge_items_review"),
        CheckConstraint("trust_status in ('extracted', 'conflict', 'manual')", name="ck_knowledge_items_trust"),
        CheckConstraint(
            "source_class in ('official_site', 'same_brand_host', 'manual', 'off_site', 'unknown')",
            name="ck_knowledge_items_source_class",
        ),
        CheckConstraint("freshness_status in ('fresh', 'aging', 'stale', 'unknown')", name="ck_knowledge_items_freshness"),
        CheckConstraint("credibility_score BETWEEN 0 AND 100", name="ck_knowledge_items_credibility"),
        Index("ix_knowledge_items_library_cred", "library_id", "credibility_score"),
        Index("ix_knowledge_items_library_fresh", "library_id", "freshness_status"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    library_id: Mapped[str] = mapped_column(ForeignKey("knowledge_libraries.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("crawl_jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    page_id: Mapped[str | None] = mapped_column(ForeignKey("crawled_pages.id", ondelete="SET NULL"), nullable=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    evidence: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    review_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending", index=True)
    trust_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="extracted")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    extracted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    source_class: Mapped[str] = mapped_column(String(32), nullable=False, server_default="unknown")
    credibility_score: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    credibility_reasons: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    freshness_status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="unknown")
    freshness_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    conflict_group_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_conflicts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    section_title: Mapped[str] = mapped_column(String(120), nullable=False, server_default="", deferred=True)
    section_path: Mapped[str] = mapped_column(String(240), nullable=False, server_default="", deferred=True)
    entity_key: Mapped[str] = mapped_column(String(120), nullable=False, server_default="", deferred=True)
    library: Mapped[KnowledgeLibrary] = relationship(back_populates="items")
    conflict_group: Mapped["KnowledgeConflict | None"] = relationship(foreign_keys=[conflict_group_id])


class RetrievalQuery(Base):
    __tablename__ = "retrieval_queries"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    question: Mapped[str] = mapped_column(String(500), nullable=False)
    merchant_id: Mapped[str | None] = mapped_column(ForeignKey("merchants.id", ondelete="SET NULL"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, server_default="")
    confirmed_only: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    result_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    mode: Mapped[str] = mapped_column(String(16), nullable=False, server_default="keyword")
    channel_stats: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    merchant_id: Mapped[str | None] = mapped_column(ForeignKey("merchants.id", ondelete="SET NULL"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    messages: Mapped[list["ChatMessage"]] = relationship(back_populates="conversation", cascade="all, delete-orphan", order_by="ChatMessage.created_at")


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("role in ('user', 'assistant')", name="ck_chat_messages_role"),
        CheckConstraint("status in ('completed', 'failed', 'unconfigured', 'no_knowledge')", name="ck_chat_messages_status"),
        CheckConstraint("trust in ('grounded', 'unverified', 'not_applicable')", name="ck_chat_messages_trust"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="completed")
    trust: Mapped[str] = mapped_column(String(20), nullable=False, server_default="not_applicable")
    model_name: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    error_message: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    refuse_reason: Mapped[str] = mapped_column(String(32), nullable=False, server_default="")
    provider: Mapped[str] = mapped_column(String(32), nullable=False, server_default="")
    conversation: Mapped[Conversation] = relationship(back_populates="messages")
    sources: Mapped[list["MessageSource"]] = relationship(back_populates="message", cascade="all, delete-orphan")


class MessageSource(Base):
    __tablename__ = "message_sources"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    message_id: Mapped[str] = mapped_column(ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False, index=True)
    item_id: Mapped[str | None] = mapped_column(ForeignKey("knowledge_items.id", ondelete="SET NULL"), nullable=True, index=True)
    merchant_name: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    kind: Mapped[str] = mapped_column(String(32), nullable=False, server_default="")
    kind_label: Mapped[str] = mapped_column(String(32), nullable=False, server_default="")
    review_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="")
    content: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    evidence: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    source_url: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    score: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    cited: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    passage_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), ForeignKey("page_passages.id", ondelete="SET NULL"), nullable=True, index=True)
    credibility_score: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    freshness_status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="")
    source_class: Mapped[str] = mapped_column(String(32), nullable=False, server_default="")
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    message: Mapped[ChatMessage] = relationship(back_populates="sources")


class PagePassage(Base):
    __tablename__ = "page_passages"
    __table_args__ = (UniqueConstraint("library_id", "content_hash", name="uq_page_passages_library_hash"),)

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    library_id: Mapped[str] = mapped_column(ForeignKey("knowledge_libraries.id", ondelete="CASCADE"), nullable=False, index=True)
    merchant_id: Mapped[str | None] = mapped_column(ForeignKey("merchants.id", ondelete="SET NULL"), nullable=True, index=True)
    page_id: Mapped[str | None] = mapped_column(ForeignKey("crawled_pages.id", ondelete="SET NULL"), nullable=True, index=True)
    source_url: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(JSONB, nullable=True)
    crawled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    source_class: Mapped[str] = mapped_column(String(32), nullable=False, server_default="unknown")
    credibility_score: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    credibility_reasons: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    freshness_status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="unknown")
    snippet: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    image_url: Mapped[str] = mapped_column(String(500), nullable=False, server_default="", deferred=True)
    ocr_confidence: Mapped[float | None] = mapped_column(Float, nullable=True, deferred=True)
    section_title: Mapped[str] = mapped_column(String(120), nullable=False, server_default="", deferred=True)


class DegeoJob(Base):
    __tablename__ = "degeo_jobs"
    __table_args__ = (
        CheckConstraint(
            "status in ('queued', 'running', 'cancelling', 'cancelled', 'completed', 'failed')",
            name="ck_degeo_jobs_status",
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_id: Mapped[str | None] = mapped_column(ForeignKey("monitor_batches.id", ondelete="SET NULL"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="queued", index=True)
    current_step: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    pipeline: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    total: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    done: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    failed: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    report: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    error_message: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    engine_version: Mapped[str] = mapped_column(String(40), nullable=False, server_default="jianyin-degeo-v8.0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    merchant: Mapped[Merchant] = relationship(back_populates="degeo_jobs")
    runs: Mapped[list["DegeoRun"]] = relationship(back_populates="job")
    tasks: Mapped[list["DegeoTask"]] = relationship(back_populates="job")


class DegeoRun(Base):
    __tablename__ = "degeo_runs"
    __table_args__ = (
        CheckConstraint("status in ('completed', 'insufficient', 'failed')", name="ck_degeo_runs_status"),
        CheckConstraint(
            "method in ('degeo', 'dk_gap', 'keyword', 'bge', 'single_layer', 'agentgeo_baseline')",
            name="ck_degeo_runs_method",
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("degeo_jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    question_id: Mapped[str | None] = mapped_column(ForeignKey("monitor_questions.id", ondelete="SET NULL"), nullable=True, index=True)
    question_text: Mapped[str] = mapped_column(String(400), nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="completed", index=True)
    method: Mapped[str] = mapped_column(String(32), nullable=False, server_default="degeo", index=True)
    engine_version: Mapped[str] = mapped_column(String(40), nullable=False, server_default="jianyin-degeo-v8.0")
    scene: Mapped[str] = mapped_column(String(40), nullable=False, server_default="")
    verdict: Mapped[str] = mapped_column(String(32), nullable=False, server_default="")
    dual: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    intent: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    judge: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    diagnosis: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    actions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    traces: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    gaps: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    evidence: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    features: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    retrieve_calls: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    merchant: Mapped[Merchant] = relationship(back_populates="degeo_runs")
    job: Mapped[DegeoJob | None] = relationship(back_populates="runs")


class DegeoTask(Base):
    __tablename__ = "degeo_tasks"
    __table_args__ = (
        UniqueConstraint("merchant_id", "fingerprint", name="uq_degeo_tasks_merchant_fingerprint"),
        CheckConstraint("abc in ('A', 'B', 'C')", name="ck_degeo_tasks_abc"),
        CheckConstraint("status in ('pending', 'in_progress', 'done', 'skipped')", name="ck_degeo_tasks_status"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("degeo_jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("degeo_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    abc: Mapped[str] = mapped_column(String(1), nullable=False, server_default="C")
    action_type: Mapped[str] = mapped_column(String(40), nullable=False, server_default="do_not_act")
    scene: Mapped[str] = mapped_column(String(40), nullable=False, server_default="")
    fingerprint: Mapped[str] = mapped_column(String(160), nullable=False, server_default="")
    title: Mapped[str] = mapped_column(String(120), nullable=False, server_default="")
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    consumer_need: Mapped[str] = mapped_column(String(400), nullable=False, server_default="")
    monitor_note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    suggested_fix: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    target: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    rationale: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    verify_later: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending", index=True)
    evidence: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    extra: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    merchant: Mapped[Merchant] = relationship(back_populates="degeo_tasks")
    job: Mapped[DegeoJob | None] = relationship(back_populates="tasks")


class KnowledgeConflict(Base):
    __tablename__ = "knowledge_conflicts"
    __table_args__ = (Index("ix_knowledge_conflicts_library", "library_id"),)

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    library_id: Mapped[str] = mapped_column(ForeignKey("knowledge_libraries.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    item_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    normalized_values: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    library: Mapped[KnowledgeLibrary] = relationship(back_populates="conflicts")
