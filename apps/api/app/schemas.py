import re
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.monitor.catalog import platform_ids
from app.models import INDUSTRIES

SITE_PATTERN = re.compile(r"^https?://.+")


class MerchantIn(BaseModel):
    name: str = Field(max_length=80)
    site: str = Field(max_length=300)
    industry: str
    city: str = "未填写"
    competitors: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("name", "site", "city")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("name")
    @classmethod
    def require_name(cls, value: str) -> str:
        if not value:
            raise ValueError("请填写商家名称。")
        return value

    @field_validator("site")
    @classmethod
    def require_site(cls, value: str) -> str:
        if SITE_PATTERN.fullmatch(value) is None:
            raise ValueError("官网需要以 http:// 或 https:// 开头。")
        return value

    @field_validator("industry")
    @classmethod
    def require_industry(cls, value: str) -> str:
        if value not in INDUSTRIES:
            raise ValueError("请选择行业。")
        return value

    @field_validator("city")
    @classmethod
    def default_city(cls, value: str) -> str:
        return value or "未填写"

    @field_validator("competitors")
    @classmethod
    def clean_competitors(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        names: list[str] = []
        for item in value:
            name = item.strip()
            if not name or name in seen:
                continue
            if len(name) > 80:
                raise ValueError("竞品名称过长。")
            seen.add(name)
            names.append(name)
        return names


class MerchantOut(BaseModel):
    id: UUID
    name: str
    site: str
    industry: str
    city: str
    competitors: list[str]


def _unique_text(value: list[str], *, limit: int, empty_message: str) -> list[str]:
    seen: set[str] = set()
    items: list[str] = []
    for raw in value:
        text = raw.strip()
        if not text or text in seen:
            continue
        if len(text) > limit:
            raise ValueError("内容过长。")
        seen.add(text)
        items.append(text)
    if not items:
        raise ValueError(empty_message)
    return items


class TaskIn(BaseModel):
    merchant_id: UUID
    task_name: str = Field(max_length=80)
    description: str = Field(default="", max_length=400)
    prompts: list[str] = Field(min_length=1, max_length=20)
    platforms: list[str] = Field(min_length=1, max_length=10)

    @field_validator("task_name", "description")
    @classmethod
    def strip_task_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("task_name")
    @classmethod
    def require_task_name(cls, value: str) -> str:
        if not value:
            raise ValueError("请填写任务名称。")
        return value

    @field_validator("prompts")
    @classmethod
    def clean_prompts(cls, value: list[str]) -> list[str]:
        return _unique_text(value, limit=300, empty_message="请至少填写一个监测问题。")

    @field_validator("platforms")
    @classmethod
    def clean_platforms(cls, value: list[str]) -> list[str]:
        names = _unique_text(value, limit=40, empty_message="请至少选择一个平台。")
        allowed = set(platform_ids())
        unknown = [name for name in names if name not in allowed]
        if unknown:
            raise ValueError("所选平台不在可配置名单中。")
        return names


class TaskOut(BaseModel):
    id: UUID
    merchant_id: UUID
    merchant_name: str
    task_name: str
    status: str
    description: str
    prompts: list[str]
    platforms: list[str]
    created_at: datetime
    updated_at: datetime


class DiagnosisIn(BaseModel):
    merchant_id: UUID | None = None
    url: str = ""

    @field_validator("url")
    @classmethod
    def strip_url(cls, value: str) -> str:
        return value.strip()


class CheckOut(BaseModel):
    id: UUID
    key: str
    title: str
    status: str
    score: int
    max_score: int
    summary: str
    detail: str
    suggestion: str
    evidence: dict[str, object]
    sort_order: int


class ReportOut(BaseModel):
    id: UUID
    merchant_id: UUID | None
    merchant_name: str
    requested_url: str
    final_url: str
    status: str
    current_step: str
    score: int | None
    band: str
    band_label: str
    rule_version: str
    extract_mode: str
    extract_evidence: dict[str, object]
    summary: str
    error_message: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    checks: list[CheckOut]


class CompareOut(BaseModel):
    left: ReportOut
    right: ReportOut
    deltas: list[dict[str, object]]
