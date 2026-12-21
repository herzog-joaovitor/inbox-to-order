from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ITO_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://ito:ito@localhost:5432/inbox_to_order"
    cors_origins: str = "http://localhost:5173"

    # "rules" needs no API key; "claude" reads its credentials from the environment.
    extractor: Literal["rules", "claude"] = "rules"
    claude_model: str = "claude-opus-5-6"
    claude_effort: Literal["low", "medium", "high"] = "low"
    # Once today's calls (UTC) reach this, orders fall back to the rules and always go to a person.
    daily_budget_usd: float = 1.0

    auto_approve: bool = True
    max_text_chars: int = 10_000
    max_pdf_bytes: int = 2_000_000
    max_pdf_pages: int = 5

    erp_url: str = "http://localhost:8000/erp/orders"
    job_max_attempts: int = 3


@lru_cache
def get_settings() -> Settings:
    return Settings()
