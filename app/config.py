from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "test", "production"] = Field(default="development")
    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/sales_ops"
    )
    jwt_secret: str = Field(default="dev-secret-change-in-production-32bytes!")
    jwt_algorithm: str = Field(default="HS256")
    jwt_expire_minutes: int = Field(default=60)
    webhook_secret: str = Field(default="dev-webhook-secret-change-in-production")
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.app_env == "production":
            if (
                not self.jwt_secret
                or self.jwt_secret.startswith("dev-secret")
                or len(self.jwt_secret) < 32
            ):
                raise ValueError(
                    "APP_ENV=production requires a strong JWT_SECRET (>= 32 chars)"
                )
            if (
                not self.webhook_secret
                or self.webhook_secret.startswith("dev-webhook")
                or len(self.webhook_secret) < 16
            ):
                raise ValueError(
                    "APP_ENV=production requires a strong WEBHOOK_SECRET (>= 16 chars)"
                )
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    llm_provider: Literal["openai", "anthropic", "ollama", "mock"] = Field(
        default="mock"
    )
    llm_model: str = Field(default="gpt-4o-mini")
    openai_api_key: str = Field(default="")
    anthropic_api_key: str = Field(default="")
    ollama_base_url: str = Field(default="http://localhost:11434/v1")

    playbook_path: str = Field(default="playbooks/outreach_v1.yaml")
    company_directory_path: str = Field(default="data/company_directory.json")

    default_weights: dict[str, float] = Field(
        default_factory=lambda: {
            "budget_multiplier": 1.0,
            "headcount_multiplier": 1.0,
            "visits_multiplier": 1.0,
        }
    )
    default_confidence_threshold: float = Field(default=0.70)
    default_high_value_deal_usd: Decimal = Field(default=Decimal("25000.00"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
