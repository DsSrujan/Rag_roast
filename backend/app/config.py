"""Application configuration and Windows-safe filesystem paths."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")


def _parse_origins(raw: str | None) -> list[str]:
    if not raw:
        return ["http://localhost:5173", "http://127.0.0.1:5173"]
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def _normalize_database_url(raw: str | None) -> str:
    url = (raw or "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    return url


@dataclass(frozen=True)
class Settings:
    """Centralized configuration loaded from environment variables."""

    backend_dir: Path = BACKEND_DIR
    data_dir: Path = BACKEND_DIR / "data"
    repos_dir: Path = Path(tempfile.gettempdir()) / "reporoast_repos"
    chroma_dir: Path = BACKEND_DIR / "data" / "chroma"
    db_path: Path = BACKEND_DIR / "data" / "reporoast.db"

    database_url: str = field(
        default_factory=lambda: _normalize_database_url(os.getenv("DATABASE_URL"))
    )
    cf_account_id: str = field(
        default_factory=lambda: os.getenv("CF_ACCOUNT_ID", "").strip()
    )
    cf_api_token: str = field(
        default_factory=lambda: os.getenv("CF_API_TOKEN", "").strip()
    )
    cf_embedding_model: str = field(
        default_factory=lambda: os.getenv(
            "CF_EMBEDDING_MODEL", "@cf/baai/bge-small-en-v1.5"
        ).strip()
    )
    gemini_api_key: str = field(
        default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip()
    )
    hf_token: str = field(default_factory=lambda: os.getenv("HF_TOKEN", "").strip())
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", ""))
    groq_model: str = field(
        default_factory=lambda: os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
    )
    embedding_model: str = field(
        default_factory=lambda: os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
    )
    frontend_origins: list[str] = field(
        default_factory=lambda: _parse_origins(os.getenv("FRONTEND_ORIGINS"))
    )
    frontend_origin_regex: str | None = field(
        default_factory=lambda: os.getenv("FRONTEND_ORIGIN_REGEX", "").strip() or None
    )

    clone_depth: int = 300
    max_file_size_bytes: int = 200 * 1024  # 200 KB
    max_chat_steps: int = 4
    max_roast_steps: int = 6

    @property
    def use_postgres(self) -> bool:
        return bool(self.database_url)

    def ensure_directories(self) -> None:
        """Create required local directories (skip Chroma dir when using Postgres/pgvector)."""
        self.repos_dir.mkdir(parents=True, exist_ok=True)
        if not self.use_postgres:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            self.chroma_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
