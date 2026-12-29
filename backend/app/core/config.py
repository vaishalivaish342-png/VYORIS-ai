from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "VYORIS"
    app_version: str = "1.0.0"
    environment: str = "development"
    debug: bool = False
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Database: PostgreSQL by default in production; SQLite supported for standalone local runs/tests
    database_url: str = "sqlite:///./data/evidencegraph.db"

    # Security
    jwt_secret_key: str = Field(default="")
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 7
    encryption_key: str = Field(default="")

    # Brute force protection
    max_failed_login_attempts: int = 5
    login_lockout_minutes: int = 15

    # Controlled initial admin bootstrap
    bootstrap_admin_email: str = ""
    bootstrap_admin_password: str = ""
    bootstrap_admin_name: str = "Platform Administrator"
    bootstrap_tenant_name: str = "Default Workspace"

    # LLM Provider (optional OpenAI-compatible endpoint: Qwen, vLLM, Ollama, OpenAI, etc.)
    llm_provider: str = ""
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_seconds: int = 45

    # Storage paths
    upload_dir: str = "./data/uploads"
    model_artifact_dir: str = "./data/models"
    max_upload_mb: int = 50

    # Strict read-only safety invariant — NEVER allowed to become True
    execution_allowed: bool = False

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: object) -> object:
        if isinstance(value, str):
            url = value.strip()
            if url.startswith("postgres://"):
                return "postgresql+psycopg2://" + url[len("postgres://"):]
            if url.startswith("postgresql://"):
                return "postgresql+psycopg2://" + url[len("postgresql://"):]
        return value

    @field_validator("execution_allowed", mode="before")
    @classmethod
    def enforce_read_only(cls, _value: object) -> bool:
        return False

    @property
    def cors_origin_list(self) -> List[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def ensure_directories(self) -> None:
        Path(self.upload_dir).mkdir(parents=True, exist_ok=True)
        Path(self.model_artifact_dir).mkdir(parents=True, exist_ok=True)
        if self.database_url.startswith("sqlite:///"):
            raw_path = self.database_url.replace("sqlite:///", "", 1)
            if raw_path and raw_path != ":memory:":
                Path(raw_path).parent.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
