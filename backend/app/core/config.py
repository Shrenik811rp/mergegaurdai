"""Typed application configuration for MergeGuard AI."""

import json
from functools import lru_cache
from typing import Annotated, Any, Literal
from urllib.parse import parse_qsl, quote_plus, urlencode, urlsplit, urlunsplit

from pydantic import AliasChoices, Field, SecretStr, computed_field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

CapabilityTier = Literal[
    "tier:lightweight",
    "tier:balanced",
    "tier:free-fallback",
    "tier:embedding",
]

AppEnv = Literal["development", "staging", "production", "test"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

_PLACEHOLDER_PREFIXES: tuple[str, ...] = ("YOUR_", "PLACEHOLDER", "CHANGEME", "EXAMPLE_")


def _is_real_secret(secret: SecretStr | None) -> bool:
    """Return True if a SecretStr holds a non-empty, non-placeholder value."""
    if secret is None:
        return False
    value = secret.get_secret_value().strip()
    if not value:
        return False
    upper_value = value.upper()
    return not upper_value.startswith(_PLACEHOLDER_PREFIXES)


class Settings(BaseSettings):
    """Application settings loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    app_env: AppEnv = "development"
    log_level: LogLevel = "INFO"
    default_model_tier: CapabilityTier = "tier:lightweight"

    # API & CORS
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://localhost:3000"],
        validation_alias=AliasChoices("CORS_ORIGINS", "CORS_ALLOWED_ORIGINS"),
    )

    # Optional LLM & VCS provider credentials (never logged or exposed)
    gemini_api_key: SecretStr | None = Field(default=None)
    openai_api_key: SecretStr | None = Field(default=None)
    anthropic_api_key: SecretStr | None = Field(default=None)
    openrouter_api_key: SecretStr | None = Field(default=None)
    github_token: SecretStr | None = Field(default=None)

    # Atomic PostgreSQL settings
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "mergeguard"
    postgres_user: str = "mergeguard"
    postgres_password: SecretStr = Field(default=SecretStr("mergeguard"))
    database_url_override: str | None = Field(default=None, validation_alias="DATABASE_URL")

    # Atomic MongoDB settings
    mongo_host: str = "localhost"
    mongo_port: int = 27017
    mongo_db: str = "mergeguard"
    mongodb_url_override: str | None = Field(default=None, validation_alias="MONGODB_URL")

    # Atomic Redis settings
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    redis_url_override: str | None = Field(default=None, validation_alias="REDIS_URL")

    # Operational knobs
    db_pool_size: int = 5
    db_max_overflow: int = 10
    healthcheck_timeout_sec: float = 3.0
    embedding_dimension: int = 768
    default_cache_ttl_sec: int = 1800

    # Dynamic Model Discovery & LLM Router settings
    gemini_api_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    openai_api_base_url: str = "https://api.openai.com/v1"
    anthropic_api_base_url: str = "https://api.anthropic.com/v1"
    openrouter_api_base_url: str = "https://openrouter.ai/api/v1"
    ollama_api_base_url: str = "http://127.0.0.1:11434"
    model_cost_registry_url: str = (
        "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
    )
    model_discovery_ttl_sec: int = 21600
    model_discovery_timeout_sec: float = 10.0
    model_smoke_test_timeout_sec: float = 8.0
    model_cooldown_sec: int = 120
    min_lightweight_context_tokens: int = 32000
    llm_request_timeout_sec: float = 60.0
    model_registry_cache_key: str = "models:registry:active"
    model_cooldown_key_prefix: str = "models:cooldown"

    # Hybrid RAG Pipeline settings
    rag_chunk_max_chars: int = 1200
    rag_chunk_overlap_chars: int = 150
    rag_top_k: int = 5
    rag_rrf_k: int = 60
    rag_vector_weight: float = 0.6
    rag_lexical_weight: float = 0.4
    rag_cache_ttl_sec: int = 1800

    # GitHub & FastMCP Server settings
    github_api_base_url: str = "https://api.github.com"
    github_web_base_url: str = "https://github.com"
    github_api_timeout_sec: float = 15.0
    github_pr_cache_ttl_sec: int = 3600
    github_commit_cache_ttl_sec: int = 86400
    github_retry_attempts: int = 2
    github_webhook_secret: str = ""
    mcp_server_host: str = "0.0.0.0"
    mcp_server_port: int = 8001

    # LangGraph Agent settings
    agent_default_review_tier: CapabilityTier = "tier:balanced"
    agent_max_findings: int = 25
    agent_strict_line_verification: bool = True

    # API Streaming & Analytics settings
    sse_keepalive_interval_sec: float = 15.0
    analytics_default_lookback_days: int = 30

    # Automated Evaluation & MLflow settings
    eval_faithfulness_threshold: float = 0.75
    eval_hallucination_max_rate: float = 0.15
    mlflow_tracking_uri: str = "sqlite:///evals/mlflow.db"
    mlflow_experiment_name: str = "mergeguard-ai-evals"
    mergeguard_api_base_url: str = "http://localhost:8000"

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                return json.loads(stripped)
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url(self) -> str:
        """Return overridden DATABASE_URL (normalized for asyncpg) or build from atomic settings."""
        async_scheme = "postgresql+asyncpg"
        if self.database_url_override and self.database_url_override.strip():
            raw = self.database_url_override.strip()
            if raw.startswith("postgres:") or raw.startswith("postgresql:"):
                raw = f"{async_scheme}://" + raw.split("://", 1)[1]
            parts = urlsplit(raw)
            if parts.query:
                filtered_q: list[tuple[str, str]] = []
                for k, v in parse_qsl(parts.query, keep_blank_values=True):
                    if k == "channel_binding":
                        continue
                    if k == "sslmode":
                        filtered_q.append(("ssl", v))
                    else:
                        filtered_q.append((k, v))
                raw = urlunsplit(
                    (parts.scheme, parts.netloc, parts.path, urlencode(filtered_q), parts.fragment)
                )
            return raw
        user = quote_plus(self.postgres_user)
        password = quote_plus(self.postgres_password.get_secret_value())
        return f"{async_scheme}://{user}:{password}@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def postgres_checkpoint_dsn(self) -> str:
        """Return a libpq postgresql DSN for psycopg / AsyncPostgresSaver."""
        sync_scheme = "postgresql"
        if self.database_url_override and self.database_url_override.strip():
            raw = self.database_url_override.strip()
            if raw.startswith("postgres:"):
                return f"{sync_scheme}://" + raw.split("://", 1)[1]
            return raw.replace("+asyncpg", "", 1)
        user = quote_plus(self.postgres_user)
        password = quote_plus(self.postgres_password.get_secret_value())
        return f"{sync_scheme}://{user}:{password}@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def mongodb_url(self) -> str:
        """Return overridden MONGODB_URL or build MongoDB URL from atomic settings."""
        if self.mongodb_url_override and self.mongodb_url_override.strip():
            return self.mongodb_url_override.strip()
        scheme = "mongodb"
        return f"{scheme}://{self.mongo_host}:{self.mongo_port}/{self.mongo_db}"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def redis_url(self) -> str:
        """Return overridden REDIS_URL or build Redis URL from atomic settings."""
        if self.redis_url_override and self.redis_url_override.strip():
            return self.redis_url_override.strip()
        scheme = "redis"
        return f"{scheme}://{self.redis_host}:{self.redis_port}/{self.redis_db}"

    def configured_providers(self) -> list[str]:
        """Return names of LLM providers that have a real (non-placeholder) API key."""
        provider_keys: dict[str, SecretStr | None] = {
            "gemini": self.gemini_api_key,
            "openai": self.openai_api_key,
            "anthropic": self.anthropic_api_key,
            "openrouter": self.openrouter_api_key,
        }
        return [name for name, key in provider_keys.items() if _is_real_secret(key)]

    def github_auth_mode(self) -> Literal["token", "unauthenticated"]:
        """Return whether GITHUB_TOKEN is configured with a real non-placeholder value."""
        return "token" if _is_real_secret(self.github_token) else "unauthenticated"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
