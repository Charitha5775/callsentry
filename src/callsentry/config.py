"""Application configuration with safe defaults and environment validation."""

from functools import lru_cache
from typing import Dict

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "CallSentry"
    app_env: str = "development"
    log_level: str = "INFO"

    database_url: str = "sqlite+aiosqlite:///./callsentry.db"
    db_pool_size: int = 20
    db_max_overflow: int = 30

    # Format: "role:key,role:key"
    callsentry_api_keys: str = (
        "admin:cs_dev_admin_key_change_me,"
        "ingestor:cs_dev_ingest_key_change_me,"
        "auditor:cs_dev_audit_key_change_me,"
        "viewer:cs_dev_view_key_change_me"
    )
    jwt_secret: str = "dev-only-jwt-secret-replace-with-32-plus-char-random-value"
    jwt_algorithm: str = "HS256"
    auth_required: bool = True

    rate_limit_requests_per_minute: int = 6000
    rate_limit_burst: int = 500

    max_transcript_length: int = 32000
    max_timestamp_future_skew_seconds: int = 300
    max_timestamp_past_age_days: int = 365

    embedded_workers: bool = True
    worker_concurrency: int = Field(default=4, ge=1, le=64)
    queue_poll_interval_ms: int = Field(default=50, ge=10, le=5000)
    job_max_attempts: int = Field(default=5, ge=1, le=20)
    job_base_backoff_seconds: float = Field(default=0.25, ge=0.01)
    job_max_backoff_seconds: float = Field(default=30.0, ge=0.05)
    job_lock_timeout_seconds: int = Field(default=30, ge=5)

    semantic_evaluator_enabled: bool = True
    risk_high_threshold: float = 40.0
    risk_critical_threshold: float = 75.0
    pii_masking_enabled: bool = True
    audit_retention_days: int = 365

    seed_demo_data: bool = True
    cors_origins: str = "*"

    def parsed_api_keys(self) -> Dict[str, str]:
        """Return mapping of api_key -> role without exposing secrets in logs."""
        mapping: Dict[str, str] = {}
        for item in self.callsentry_api_keys.split(","):
            item = item.strip()
            if not item or ":" not in item:
                continue
            role, key = item.split(":", 1)
            role = role.strip().lower()
            key = key.strip()
            if role and key:
                mapping[key] = role
        return mapping


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
