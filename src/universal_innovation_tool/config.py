"""Application configuration for universal_innovation_tool."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from pydantic import BaseModel, Field, field_validator

from universal_innovation_tool.evidence import ResearchDepth

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


def default_storage_path() -> Path:
    """Return the default local SQLite database path inside the user's home directory."""
    return Path.home() / ".universal_innovation_tool" / "research.db"


class AppConfig(BaseModel):
    """Validated runtime configuration loaded from environment variables or a local config file."""

    storage_path: Path = Field(default_factory=default_storage_path)
    storage_enabled: bool = True
    log_level: LogLevel = "INFO"
    request_timeout: float = Field(default=15.0, ge=1.0, le=120.0)
    default_research_depth: ResearchDepth = ResearchDepth.STANDARD
    http_max_retries: int = Field(default=2, ge=0, le=5)
    http_retry_backoff_seconds: float = Field(default=0.5, ge=0.0, le=10.0)
    http_max_retry_after_seconds: float = Field(default=10.0, ge=0.0, le=60.0)
    max_research_sources: int = Field(default=10, ge=1, le=50)
    max_concurrent_requests: int = Field(default=4, ge=1, le=20)
    cache_ttl: int = Field(default=300, ge=0, le=86400)
    max_response_bytes: int = Field(default=2_097_152, ge=1024, le=20_971_520)
    rate_limit_per_second: float = Field(default=2.0, ge=0.1, le=20.0)
    respect_robots_txt: bool = True
    allow_private_network: bool = False
    optional_search_provider: str = ""
    optional_search_api_key: str = ""
    user_agent: str = "universal_innovation_tool/0.2.0 (+https://modelcontextprotocol.io)"

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> str:
        if isinstance(value, str):
            return value.strip().upper()
        return "INFO"

    @field_validator("default_research_depth", mode="before")
    @classmethod
    def _normalize_research_depth(cls, value: object) -> str:
        if isinstance(value, ResearchDepth):
            return value.value
        if isinstance(value, str):
            return value.strip().lower()
        return ResearchDepth.STANDARD.value

    @classmethod
    def load(cls, config_file: Path | None = None, env_file: Path | None = None) -> AppConfig:
        """Load configuration from optional JSON config file, .env file, and environment."""
        raw: dict[str, object] = {}

        if config_file is not None and config_file.exists():
            loaded = json.loads(config_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw.update(loaded)

        env_values: dict[str, str | None] = {}
        if env_file is not None and env_file.exists():
            env_values.update(dotenv_values(env_file))
        elif Path(".env").exists():
            env_values.update(dotenv_values(".env"))

        def get_env(key: str) -> str | None:
            val = os.environ.get(key)
            if val is not None and val != "":
                return val
            file_val = env_values.get(key)
            if file_val is not None and file_val != "":
                return file_val
            return None

        env_map: dict[str, tuple[str, type[object]]] = {
            "RESEARCH_STORAGE_PATH": ("storage_path", Path),
            "RESEARCH_STORAGE_ENABLED": ("storage_enabled", bool),
            "LOG_LEVEL": ("log_level", str),
            "REQUEST_TIMEOUT": ("request_timeout", float),
            "DEFAULT_RESEARCH_DEPTH": ("default_research_depth", str),
            "HTTP_MAX_RETRIES": ("http_max_retries", int),
            "HTTP_RETRY_BACKOFF_SECONDS": ("http_retry_backoff_seconds", float),
            "HTTP_MAX_RETRY_AFTER_SECONDS": ("http_max_retry_after_seconds", float),
            "MAX_RESEARCH_SOURCES": ("max_research_sources", int),
            "MAX_CONCURRENT_REQUESTS": ("max_concurrent_requests", int),
            "CACHE_TTL": ("cache_ttl", int),
            "MAX_RESPONSE_BYTES": ("max_response_bytes", int),
            "RATE_LIMIT_PER_SECOND": ("rate_limit_per_second", float),
            "RESPECT_ROBOTS_TXT": ("respect_robots_txt", bool),
            "OPTIONAL_SEARCH_PROVIDER": ("optional_search_provider", str),
            "OPTIONAL_SEARCH_API_KEY": ("optional_search_api_key", str),
        }

        for env_key, (field_name, caster) in env_map.items():
            val = get_env(env_key)
            if val is None:
                continue
            if caster is bool:
                raw[field_name] = val.strip().lower() in {"1", "true", "yes", "on"}
            elif caster is Path:
                raw[field_name] = Path(val).expanduser()
            elif caster is int:
                raw[field_name] = int(val)
            elif caster is float:
                raw[field_name] = float(val)
            else:
                raw[field_name] = val

        return cls.model_validate(raw)

    def redacted_summary(self) -> dict[str, object]:
        """Return a safe configuration summary with secrets redacted."""
        data = self.model_dump(mode="json")
        if data.get("optional_search_api_key"):
            data["optional_search_api_key"] = "***REDACTED***"
        return data
