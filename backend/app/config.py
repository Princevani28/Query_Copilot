"""Application settings (12-factor: everything comes from environment variables)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_SECRET = "dev-only-change-me-dev-only-change-me"
_INSECURE_RUNNER_KEY = "dev-only-runner-key-change-me-dev-only"


class Settings(BaseSettings):
    """Typed settings. See `.env.example` for documentation of every variable."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- runtime ---
    env: Literal["dev", "test", "prod"] = "dev"
    log_level: str = "INFO"
    log_json: bool = True
    cors_origins: str = "http://localhost:3000,http://localhost:5173"
    trust_proxy_headers: bool = False  # only enable behind a proxy you control

    # --- databases ---
    app_database_url: str = "postgresql+asyncpg://qc_app:qc_app_pw@localhost:5432/querycopilot"
    target_database_url: str = "postgresql+asyncpg://qc_readonly:qc_ro_pw@localhost:5432/sales"
    checkpoint_dsn: str = "postgresql://qc_app:qc_app_pw@localhost:5432/querycopilot"
    checkpointer: Literal["memory", "postgres"] = "memory"
    db_pool_size: int = 10
    db_max_overflow: int = 5
    db_pool_timeout_s: int = 10
    db_statement_timeout_ms: int = 5000
    python_runner_url: str = "http://python-runner:8080"
    python_runner_api_key: SecretStr = SecretStr(_INSECURE_RUNNER_KEY)
    python_execution_timeout_s: float = Field(default=8.0, ge=1.0, le=20.0)

    # --- redis ---
    redis_url: str = "redis://localhost:6379/0"
    schema_cache_ttl_s: int = 600
    answer_cache_ttl_s: int = 3600
    history_window: int = 20

    # --- auth / limits ---
    jwt_secret: SecretStr = SecretStr(_INSECURE_SECRET)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    seed_demo_users: bool = True
    demo_user_password: SecretStr = SecretStr("ChangeMe123")
    rate_limit_user_per_min: int = 30
    rate_limit_ip_per_min: int = 60
    rate_limit_login_per_min: int = 10

    # --- guardrails / governance ---
    policy_path: str = "app/policies/policy.yaml"
    max_input_chars: int = 1000
    allowed_scripts: str = "ALL"
    injection_threshold: float = 0.7
    injection_classifier_enabled: bool = False
    injection_classifier_model: str = "protectai/deberta-v3-base-prompt-injection-v2"
    intent_min_confidence: float = 0.55
    max_retries: int = 2
    max_graph_steps: int = 40
    dry_run_enabled: bool = False
    audit_retention_days: int = 90

    # --- LLM ---
    llm_provider: Literal["hf", "groq", "mock"] = "groq"
    hf_token: SecretStr | None = None
    hf_model: str = "Qwen/Qwen2.5-Coder-32B-Instruct"
    groq_api_key: SecretStr | None = None
    groq_model: str = "llama-3.3-70b-versatile"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    hf_base_url: str | None = None  # e.g. a local TGI / vLLM OpenAI-compatible endpoint
    llm_timeout_s: float = 30.0
    llm_max_tokens: int = 600
    llm_temperature: float = 0.0
    breaker_failure_threshold: int = 5
    breaker_reset_s: float = 30.0
    prompt_version: str = "2026-11-30.v1"

    # --- voice ---
    whisper_model_size: str = "base"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_vad_filter: bool = True
    whisper_language: str | None = "en"
    max_audio_mb: int = 10
    max_audio_seconds: int = 60

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_script_set(self) -> frozenset[str]:
        return frozenset(s.strip().upper() for s in self.allowed_scripts.split(",") if s.strip())

    @model_validator(mode="after")
    def _check_prod(self) -> "Settings":
        if self.env == "prod":
            secret = self.jwt_secret.get_secret_value()
            if secret == _INSECURE_SECRET or len(secret) < 32:
                raise ValueError("JWT_SECRET must be set to a random value of >= 32 chars in prod")
            if self.seed_demo_users:
                raise ValueError("SEED_DEMO_USERS must be false in prod")
            if self.llm_provider == "mock":
                raise ValueError("LLM_PROVIDER=mock is not allowed in prod")
            runner_key = self.python_runner_api_key.get_secret_value()
            if runner_key == _INSECURE_RUNNER_KEY or len(runner_key) < 32:
                raise ValueError("PYTHON_RUNNER_API_KEY must be set to a random value of >= 32 chars in prod")
        return self


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor."""
    return Settings()
