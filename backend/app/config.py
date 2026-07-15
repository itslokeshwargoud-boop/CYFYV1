"""Application configuration.

All settings are loaded from environment variables (see `.env.example`).
Nothing is hardcoded — the model tag and base URL are configurable, so the
self-hosted DeepSeek-R1 deployment can be pointed at any Ollama server by
editing configuration alone.

CyfyClaw runs a single reasoning engine: DeepSeek-R1 on self-hosted Ollama.
There is no second model, no hosted inference provider, and no fallback.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# --- Robust .env discovery ---------------------------------------------------
# `env_file` paths in pydantic-settings are resolved relative to the process
# working directory. The backend may be started from the repo root, from
# backend/, or under Docker / systemd / gunicorn / uvicorn / pytest — so a bare
# ".env" is unreliable (launched from backend/ it looks for backend/.env and
# silently finds nothing). We resolve ABSOLUTE candidate paths from this file's
# own location, so the canonical CYFYCLAW/.env is found regardless of CWD.
_APP_DIR = Path(__file__).resolve().parent       # .../backend/app
_BACKEND_DIR = _APP_DIR.parent                    # .../backend
_REPO_ROOT = _BACKEND_DIR.parent                  # .../CYFYCLAW  (repo root)


def _discover_env_files() -> tuple[str, ...]:
    """Return existing .env paths in ascending priority (last wins).

    Real process environment variables always take precedence over any file, so
    Docker / systemd / docker-compose env injection keeps working unchanged. An
    explicit ``CYFYCLAW_ENV_FILE`` override, if set, has the highest file
    priority.
    """
    candidates = [
        _BACKEND_DIR / ".env",   # backend/.env — if a dev keeps one here
        _REPO_ROOT / ".env",     # canonical CYFYCLAW/.env
    ]
    override = os.environ.get("CYFYCLAW_ENV_FILE")
    if override:
        candidates.append(Path(override).expanduser())
    return tuple(str(p) for p in candidates if p.is_file())


_ENV_FILES = _discover_env_files()


class Settings(BaseSettings):
    """Typed application settings sourced from the environment."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- DeepSeek-R1 on self-hosted Ollama (the single reasoning engine) ----
    # Ollama exposes an OpenAI-compatible API and needs no credential. The key is
    # kept only to satisfy OpenAI-style clients; "dummy" is fine and is not sent
    # as an auth header. Point these at your Ollama server.
    deepseek_api_key: str = Field(default="dummy", alias="DEEPSEEK_API_KEY")
    # Model tag as pulled into Ollama (`ollama pull deepseek-r1:8b`).
    deepseek_model: str = Field(default="deepseek-r1:8b", alias="DEEPSEEK_MODEL")
    # Ollama OpenAI-compatible API root; "/chat/completions" is appended by the
    # client. Accepts DEEPSEEK_BASE_URL (canonical) or DEEPSEEK_API_URL (alias).
    deepseek_base_url: str = Field(
        default="http://172.18.18.201:11434/v1",
        validation_alias=AliasChoices("DEEPSEEK_BASE_URL", "DEEPSEEK_API_URL"),
    )
    deepseek_temperature: float = Field(default=0.2, alias="DEEPSEEK_TEMPERATURE")
    deepseek_max_tokens: int = Field(default=4096, alias="DEEPSEEK_MAX_TOKENS")
    # DeepSeek-R1 is a reasoning model and can be slow, so the default timeout is
    # generous.
    deepseek_timeout_seconds: float = Field(
        default=300.0,
        validation_alias=AliasChoices("DEEPSEEK_TIMEOUT", "DEEPSEEK_TIMEOUT_SECONDS"),
    )
    # When true (default), the app refuses to start if the Ollama server is
    # unreachable or the model is missing. Set false to start in degraded mode
    # instead of crash-looping.
    deepseek_startup_strict: bool = Field(
        default=True, alias="DEEPSEEK_STARTUP_STRICT"
    )

    # ---- Server ----
    api_host: str = Field(default="0.0.0.0", alias="API_HOST")
    api_port: int = Field(default=8000, alias="API_PORT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    frontend_url: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000",
        alias="FRONTEND_URL",
    )

    @property
    def cors_origins(self) -> list[str]:
        """Parse FRONTEND_URL (comma-separated) into a list of origins."""
        return [o.strip() for o in self.frontend_url.split(",") if o.strip()]

    @property
    def deepseek_configured(self) -> bool:
        """True when the backend has enough config to reach DeepSeek-R1.

        Ollama needs no credential, so only the model and base URL are required.
        """
        return bool(self.deepseek_model) and bool(self.deepseek_base_url)

    @field_validator("log_level")
    @classmethod
    def _normalize_log_level(cls, v: str) -> str:
        return v.upper()


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor (single instance per process)."""
    return Settings()


def loaded_env_files() -> tuple[str, ...]:
    """Absolute .env paths discovered and loaded, for startup diagnostics."""
    return _ENV_FILES
