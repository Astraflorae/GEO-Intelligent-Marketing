from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

API_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://geo:geo@127.0.0.1:5432/geo"
    llm_api_base_url: str = Field(default="", validation_alias=AliasChoices("API_BASE_URL", "LLM_API_BASE_URL"))
    llm_api_key: str = Field(default="", validation_alias=AliasChoices("API_KEY", "LLM_API_KEY"))
    llm_model_name: str = Field(default="", validation_alias=AliasChoices("MODEL_NAME", "LLM_MODEL_NAME"))
    llm_timeout_seconds: float = Field(default=45, validation_alias=AliasChoices("LLM_TIMEOUT_SECONDS"))
    llm_max_output_tokens: int = Field(default=2048, validation_alias=AliasChoices("LLM_MAX_OUTPUT_TOKENS"))
    llm_provider: str = Field(default="", validation_alias=AliasChoices("LLM_PROVIDER"))

    model_config = SettingsConfigDict(env_file=str(API_ROOT / ".env"), extra="ignore")

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_api_base_url.strip() and self.llm_api_key.strip() and self.llm_model_name.strip())


settings = Settings()
