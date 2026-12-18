"""Central configuration, loaded from environment / .env."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    app_name: str = "Vedic AI Platform"
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000"
    database_url: str = "postgresql+psycopg://vedic_app:CHANGE_ME@localhost:5432/vedic_platform"
    redis_url: str = "redis://localhost:6379/0"

    gemini_api_key: str = ""
    embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 768
    embedding_price_per_million: float = 0.15

    gemini_model_default: str = "gemini-3.1-flash-lite-preview"
    gemini_default_price_in: float = 0.25
    gemini_default_price_out: float = 1.50
    gemini_model_escalation: str = ""
    gemini_escalation_price_in: float = 0.0
    gemini_escalation_price_out: float = 0.0
    escalation_score_threshold: int = 4

    free_trial_seconds: int = 60
    low_balance_warn_seconds: int = 120
    idle_timeout_seconds: int = 300
    min_start_seconds: int = 60
    tick_seconds: int = 5

    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    recharge_min_paise: int = 5000
    recharge_max_paise: int = 1_000_000

    # Report prices in paise. PLACEHOLDERS - set your real pricing before launch.
    report_price_kundali_paise: int = 9900
    report_price_matching_paise: int = 14900
    report_price_transit_paise: int = 7900

    jwt_secret: str = "dev-only-insecure-secret-change-me-0123456789"
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    otp_ttl_minutes: int = 10
    otp_max_attempts: int = 5
    otp_max_per_hour: int = 5

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.app_env == "production" and (s.jwt_secret.startswith("dev-only") or len(s.jwt_secret) < 32):
        raise RuntimeError("JWT_SECRET must be set to a strong random value in production")
    return s
