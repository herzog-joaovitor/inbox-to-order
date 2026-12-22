from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ITO_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://ito:ito@localhost:5432/inbox_to_order"
    cors_origins: str = "http://localhost:5173"

    # "ai" runs an open model on Cloudflare Workers AI and needs the two settings below it.
    extractor: Literal["rules", "ai"] = "rules"
    cloudflare_account_id: str = ""
    cloudflare_api_token: SecretStr = SecretStr("")
    ai_model: str = "@cf/google/gemma-4-26b-a4b-it"
    # Cloudflare gives every account 10,000 neurons a day (UTC). Staying below that costs nothing,
    # on any plan. After this many, the rules read the orders and a person always checks them.
    daily_neurons: float = 5_000

    auto_approve: bool = True
    max_text_chars: int = 10_000
    max_pdf_bytes: int = 2_000_000
    max_pdf_pages: int = 5

    # For the public demo: per address, and how long a visitor's orders are kept.
    orders_per_hour: int = 20
    keep_hours: int = 24

    erp_url: str = "http://localhost:8000/erp/orders"
    job_max_attempts: int = 3


@lru_cache
def get_settings() -> Settings:
    return Settings()
