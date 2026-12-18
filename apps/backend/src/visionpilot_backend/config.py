"""Runtime configuration loaded strictly from environment variables."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="VISIONPILOT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    env: Literal["development", "testing", "production"] = "development"
    log_level: str = "INFO"

    # Security & pairing
    pairing_token: SecretStr = SecretStr("vp-local-dev-pairing-token")
    api_key: SecretStr | None = None
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Storage & bounded limits
    data_dir: Path = Path("./data")
    database_url: str = "sqlite+aiosqlite:///./data/visionpilot.db"
    max_image_bytes: int = Field(default=10 * 1024 * 1024, ge=16_384, le=50 * 1024 * 1024)
    retention_days: int = Field(default=14, ge=1, le=365)
    max_concurrent_commands: int = Field(default=8, ge=1, le=64)
    default_command_timeout_ms: int = Field(default=10_000, ge=500, le=60_000)
    heartbeat_timeout_sec: int = Field(default=30, ge=5, le=300)

    # Agent & LiteLLM settings
    llm_mode: Literal["mock", "litellm"] = "mock"
    llm_model: str = "openai/gpt-4o-mini"
    llm_temperature: float = Field(default=0.0, ge=0.0, le=1.0)
    default_max_iterations: int = Field(default=6, ge=1, le=20)

    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def images_dir(self) -> Path:
        path = self.data_dir / "images"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def reports_dir(self) -> Path:
        path = self.data_dir / "reports"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.images_dir()
        self.reports_dir()
