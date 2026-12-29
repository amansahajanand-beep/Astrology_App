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
    db_pool_size: int = 5          # per process; total = pool x gunicorn workers must stay under the DB connection limit
    db_max_overflow: int = 5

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
    device_free_trial_seconds: int = 60  # free seconds for new Android (device) accounts
    device_allow_reclaim: bool = False  # reinstall recovery: a known device id with no secret gets a NEW secret (see docs)
    device_free_tokens: int = 10  # welcome tokens for new Android (device) accounts
    tokens_per_reply: int = 10  # tokens spent per delivered AI reply
    low_balance_warn_seconds: int = 120
    idle_timeout_seconds: int = 300
    min_start_seconds: int = 60
    tick_seconds: int = 5

    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    # Google Play in-app purchases (Android token packs)
    google_play_package_name: str = ""
    play_verify_mode: str = "google"  # "google" (verify with Google, safe) | "trust" (credit on the app's word: TESTING ONLY)
    google_play_service_account_json: str = ""  # path to the JSON file, or the JSON itself
    # Subscriptions: product id -> tokens for the first period, tokens for each renewal, period length in days.
    # weekly_plan: 150 coins for the 3-day intro (first period), then 850 coins per week.
    play_subscriptions: str = ('{"weekly_plan": {"first": 150, "renewal": 850, "days": 7}, '
                               '"monthly": {"first": 1700, "renewal": 1700, "days": 30}, '
                               '"yearly": {"first": 4500, "renewal": 4500, "days": 365}}')
    play_token_packs: str = '{"pack1": 150, "pack2": 500, "pack3": 850, "pack4": 1800, "pack5": 3800}'  # product id -> tokens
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

    # Hardening (Phase 12)
    docs_enabled: bool = True              # forced off in production unless DOCS_ENABLED=true is set explicitly
    rate_limit_enabled: bool = True
    rate_limit_global_per_minute: int = 600  # per client IP, all endpoints except webhooks/health
    max_body_bytes: int = 1_000_000          # 1 MB for normal API calls
    max_upload_bytes: int = 25_000_000       # admin knowledge uploads
    log_json: bool = False
    consent_version: str = "2026-01"         # bump when the terms / privacy text changes

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.app_env == "production" and (s.jwt_secret.startswith("dev-only") or len(s.jwt_secret) < 32):
        raise RuntimeError("JWT_SECRET must be set to a strong random value in production")
    if s.app_env == "production":
        bad = [o for o in s.cors_origin_list if not o.startswith("https://")]
        if bad or not s.cors_origin_list:
            raise RuntimeError("CORS_ORIGINS must be a list of https:// origins in production")
        if "CHANGE_ME" in s.database_url:
            raise RuntimeError("DATABASE_URL still contains the CHANGE_ME placeholder")
        if s.play_verify_mode != "google":
            raise RuntimeError("PLAY_VERIFY_MODE must be 'google' in production (trust mode lets anyone mint tokens)")
    return s
