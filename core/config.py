from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # dotenv optional at runtime
    pass

ROOT = Path(__file__).resolve().parent.parent


def _source_url_from_env() -> str:
    """Build the read-only source DB URL from OMA_SOURCE_DATABASE_URL, else Laravel-style DB_* vars."""
    explicit = os.environ.get("OMA_SOURCE_DATABASE_URL", "")
    if explicit:
        return explicit
    g = os.environ.get
    if not (g("DB_HOST") and g("DB_DATABASE")):
        return ""
    from sqlalchemy.engine import URL
    driver = {"pgsql": "postgresql+psycopg", "postgres": "postgresql+psycopg"}.get(
        g("DB_CONNECTION", "pgsql"), "postgresql+psycopg")
    return URL.create(driver, g("DB_USERNAME"), g("DB_PASSWORD"), g("DB_HOST"),
                      int(g("DB_PORT", "5432")), g("DB_DATABASE")).render_as_string(hide_password=False)


@dataclass(frozen=True)
class Settings:
    env: str
    sqlite_path: Path
    database_url: str
    source_database_url: str
    chroma_path: Path
    max_upload_bytes: int
    llm_provider: str
    llm_model: str
    llm_base_url: str
    llm_api_key: str = ""  # secret: never log

    @classmethod
    def load(cls) -> "Settings":
        g = os.environ.get
        sqlite_path = ROOT / g("OMA_SQLITE_PATH", "data/processed/oma.sqlite")
        return cls(
            env=g("OMA_ENV", "local"),
            sqlite_path=sqlite_path,
            database_url=g("OMA_DATABASE_URL") or f"sqlite:///{sqlite_path.as_posix()}",
            source_database_url=_source_url_from_env(),
            chroma_path=ROOT / g("OMA_CHROMA_PATH", "data/processed/chroma"),
            max_upload_bytes=int(g("OMA_MAX_UPLOAD_MB", "8")) * 1024 * 1024,
            llm_provider=g("OMA_LLM_PROVIDER", ""),
            llm_model=g("OMA_LLM_MODEL", ""),
            llm_base_url=g("OMA_LLM_BASE_URL", ""),
            llm_api_key=g("OMA_LLM_API_KEY", ""),
        )

    def __repr__(self) -> str:  # keep secrets/URLs out of logs
        return f"Settings(env={self.env!r})"
