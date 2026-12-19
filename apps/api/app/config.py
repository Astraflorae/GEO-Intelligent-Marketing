import os
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

API_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://geo:geo@127.0.0.1:5432/geo"
    llm_api_base_url: str = Field(default="", validation_alias=AliasChoices("API_BASE_URL", "LLM_API_BASE_URL"))
    llm_api_key: str = Field(default="", validation_alias=AliasChoices("API_KEY", "LLM_API_KEY"))
    llm_model_name: str = Field(default="", validation_alias=AliasChoices("MODEL_NAME", "LLM_MODEL_NAME"))
    llm_timeout_seconds: float = Field(default=90, validation_alias=AliasChoices("LLM_TIMEOUT_SECONDS"))
    llm_max_output_tokens: int = Field(default=4096, validation_alias=AliasChoices("LLM_MAX_OUTPUT_TOKENS"))
    llm_provider: str = Field(default="", validation_alias=AliasChoices("LLM_PROVIDER"))

    dashscope_api_key: str = Field(default="", validation_alias=AliasChoices("DASHSCOPE_API_KEY"))
    dashscope_region: str = Field(default="cn-beijing", validation_alias=AliasChoices("DASHSCOPE_REGION"))
    dashscope_base_url: str = Field(default="", validation_alias=AliasChoices("DASHSCOPE_BASE_URL"))
    dashscope_model: str = Field(default="qwen-plus", validation_alias=AliasChoices("DASHSCOPE_MODEL"))
    dashscope_search_strategy: str = Field(default="turbo", validation_alias=AliasChoices("DASHSCOPE_SEARCH_STRATEGY"))
    dashscope_workspace: str = Field(default="", validation_alias=AliasChoices("DASHSCOPE_WORKSPACE"))
    ark_api_key: str = Field(default="", validation_alias=AliasChoices("ARK_API_KEY"))
    ark_region: str = Field(default="cn-beijing", validation_alias=AliasChoices("ARK_REGION"))
    ark_base_url: str = Field(default="", validation_alias=AliasChoices("ARK_BASE_URL"))
    ark_model: str = Field(default="doubao-seed-2-1-lite-260915", validation_alias=AliasChoices("ARK_MODEL"))
    ark_reasoning_effort: str = Field(default="minimal", validation_alias=AliasChoices("ARK_REASONING_EFFORT"))
    monitor_max_runs_per_batch: int = Field(default=40, validation_alias=AliasChoices("MONITOR_MAX_RUNS_PER_BATCH"))
    monitor_budget_cny: float = Field(default=5.0, validation_alias=AliasChoices("MONITOR_BUDGET_CNY"))
    monitor_concurrency_default: int = Field(default=8, validation_alias=AliasChoices("MONITOR_CONCURRENCY_DEFAULT"))
    monitor_concurrency_max: int = Field(default=16, validation_alias=AliasChoices("MONITOR_CONCURRENCY_MAX"))
    monitor_llm_extension: bool = Field(default=False, validation_alias=AliasChoices("MONITOR_LLM_EXTENSION"))
    monitor_fake_adapters: bool = Field(default=False, validation_alias=AliasChoices("MONITOR_FAKE_ADAPTERS"))

    model_config = SettingsConfigDict(
        env_file=None if os.getenv("GEO_ISOLATED") == "1" else str(API_ROOT / ".env"),
        extra="ignore",
    )

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_api_base_url.strip() and self.llm_api_key.strip() and self.llm_model_name.strip())


# The disposable test cluster must never inherit provider keys or a database
# address from the developer's .env. Its runner supplies a fresh environment.
if os.getenv("GEO_ISOLATED") == "1" and not os.getenv("DATABASE_URL"):
    raise RuntimeError("隔离运行缺少临时数据库地址，已停止。")
settings = Settings()
