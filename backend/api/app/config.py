"""Application settings (env-driven). Production refuses placeholder secrets."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]

PLACEHOLDER_MARKERS = ("replace-with", "change-me", "replace-this")
DEV_DEFAULT_MARKERS = ("royal-gym-local-dev-",)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT / ".env", ROOT / "backend" / "api" / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    app_base_url: str = "http://localhost:8000"
    member_app_url: str = "http://localhost:3000"
    owner_app_url: str = "http://localhost:3001"
    default_timezone: str = "Asia/Kolkata"
    currency: str = "INR"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://royal:royal@localhost:5433/royal_gym"
    test_database_url: str = "postgresql+psycopg://royal:royal@localhost:5433/royal_gym_test"
    redis_url: str = "redis://localhost:6379/0"

    # Database connection pool and query timeouts
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_pool_timeout_seconds: int = 10
    db_pool_recycle_seconds: int = 1800
    db_statement_timeout_ms: int = 15000
    redis_socket_timeout_seconds: float = 2.0

    # Reverse-proxy trust: number of trusted proxies appending to X-Forwarded-For.
    # 0 means ignore X-Forwarded-For and use the direct peer socket address.
    trusted_proxy_count: int = 0

    # Read-through Redis cache (fail-open; PostgreSQL remains authoritative)
    cache_enabled: bool = True
    cache_ttl_plans_seconds: int = 300
    cache_ttl_announcements_seconds: int = 120
    cache_ttl_products_seconds: int = 180
    cache_ttl_dashboard_seconds: int = 30

    # Structured logging (JSON forced in production)
    log_json: bool = False

    session_secret: str = "royal-gym-local-dev-session-secret-0123456789abcdef"
    otp_pepper: str = "royal-gym-local-dev-otp-pepper-0123456789abcdef"
    owner_totp_encryption_key: str = ""
    device_token_encryption_key: str = ""
    cookie_secure: bool = False
    cookie_domain: str = ""

    sms_provider: str = "dev"
    msg91_auth_key: str = ""
    msg91_sender_id: str = ""
    msg91_template_id: str = ""
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_verify_service_sid: str = ""

    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    razorpay_env: str = "test"

    storage_endpoint: str = ""
    storage_region: str = "us-east-1"
    storage_access_key: str = ""
    storage_secret_key: str = ""
    storage_private_bucket: str = "royal-gym-private"
    storage_public_bucket: str = "royal-gym-public"
    storage_force_path_style: bool = True
    storage_signed_url_ttl_seconds: int = 300
    local_storage_dir: str = str(ROOT / ".local" / "storage")

    fcm_project_id: str = ""
    fcm_service_account_file: str = ""

    whatsapp_phone_number_id: str = ""
    whatsapp_access_token: str = ""
    whatsapp_verify_token: str = "royal-gym-wa-verify"
    whatsapp_app_secret: str = ""
    whatsapp_emergency_template_name: str = ""

    sentry_dsn: str = ""
    release_version: str = "dev"

    bootstrap_owner_email: str = "owner@royalgym.local"
    bootstrap_owner_phone: str = "+919999999999"
    bootstrap_owner_name: str = "Royal Gym Owner"
    bootstrap_owner_password: str = "RoyalGym@2026"

    grace_days: int = 3
    qr_ttl_seconds: int = 60
    self_report_cutoff_hour: int = 20
    crowd_min_weeks: int = 8
    crowd_min_records: int = 500
    ml_inference_timeout_seconds: float = 5.0

    # Test-only behavior switches
    scheduler_enabled: bool = True
    rate_limit_enabled: bool = True

    # Emergency maintenance mode
    emergency_maintenance_mode: bool = False

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_test(self) -> bool:
        return self.app_env == "test"

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    def database(self) -> str:
        from rg_db.db import normalize_db_url

        return normalize_db_url(self.test_database_url if self.is_test else self.database_url)

    def check_production_safety(self) -> None:
        if not self.is_production:
            return
        problems: list[str] = []
        for name in ("session_secret", "otp_pepper", "owner_totp_encryption_key", "device_token_encryption_key"):
            value = getattr(self, name)
            if (
                not value
                or any(m in value for m in PLACEHOLDER_MARKERS)
                or any(m in value for m in DEV_DEFAULT_MARKERS)
                or len(value) < 32
            ):
                problems.append(f"{name} is missing, too short, or a placeholder/dev default")
        if self.session_secret == self.otp_pepper:
            problems.append("session_secret and otp_pepper must be distinct")
        if not self.cookie_secure:
            problems.append("cookie_secure must be true in production")
        if self.sms_provider == "dev":
            problems.append("sms_provider must not be 'dev' in production")
        if self.razorpay_env != "live" and self.razorpay_key_id:
            problems.append("razorpay_env must be 'live' in production")
        if self.whatsapp_access_token and not self.whatsapp_app_secret:
            problems.append("whatsapp_app_secret must be set when WhatsApp is configured")
        if problems:
            raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))

    def allowed_origins(self) -> list[str]:
        origins = {self.member_app_url, self.owner_app_url}
        if self.is_development or self.is_test:
            origins.update({"http://localhost:3000", "http://localhost:3001", "http://127.0.0.1:3000", "http://127.0.0.1:3001"})
        return sorted(o.rstrip("/") for o in origins if o)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
