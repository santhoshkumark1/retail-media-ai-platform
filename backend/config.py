"""Central settings, read from environment variables (.env supported).

Secrets are never hard-coded. See .env.example for every variable.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env", override=False)


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # Write connection: ingestion, approvals, logs.
    database_url: str = field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL", "postgresql+psycopg2://retail_app:retail_app@localhost:5432/retail_media"
        )
    )
    # Read-only connection: everything the AI layer (MCP tools) touches.
    readonly_database_url: str = field(
        default_factory=lambda: os.getenv("READONLY_DATABASE_URL", os.getenv("DATABASE_URL", ""))
    )
    anthropic_api_key_present: bool = field(default_factory=lambda: bool(os.getenv("ANTHROPIC_API_KEY")))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "claude-opus-5-5"))
    llm_effort: str = field(default_factory=lambda: os.getenv("LLM_EFFORT", "medium"))
    llm_max_tool_rounds: int = field(default_factory=lambda: int(os.getenv("LLM_MAX_TOOL_ROUNDS", "6")))
    # System prompt version from prompts/versions/ (v1 basic, v2 structured, v3 few-shot).
    prompt_version: str = field(default_factory=lambda: os.getenv("PROMPT_VERSION", "v2"))
    # "auto" = Claude if a key is configured, otherwise the deterministic offline agent.
    agent_mode: str = field(default_factory=lambda: os.getenv("AGENT_MODE", "auto"))
    roas_threshold: float = field(default_factory=lambda: float(os.getenv("ROAS_THRESHOLD", "2.0")))
    min_spend_for_review: float = field(default_factory=lambda: float(os.getenv("MIN_SPEND_FOR_REVIEW", "1000")))
    max_upload_mb: int = field(default_factory=lambda: int(os.getenv("MAX_UPLOAD_MB", "10")))
    max_question_chars: int = field(default_factory=lambda: int(os.getenv("MAX_QUESTION_CHARS", "1000")))
    reports_dir: Path = field(default_factory=lambda: PROJECT_ROOT / os.getenv("REPORTS_DIR", "reports"))
    logs_dir: Path = field(default_factory=lambda: PROJECT_ROOT / os.getenv("LOGS_DIR", "logs"))
    api_base_url: str = field(default_factory=lambda: os.getenv("API_BASE_URL", "http://localhost:8000"))
    debug: bool = field(default_factory=lambda: _bool("DEBUG", False))

    def resolved_agent_mode(self) -> str:
        if self.agent_mode in {"claude", "offline"}:
            return self.agent_mode
        return "claude" if self.anthropic_api_key_present else "offline"


def get_settings() -> Settings:
    """Settings are re-read on each call so tests can monkeypatch the environment."""
    return Settings()
