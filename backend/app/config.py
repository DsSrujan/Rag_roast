"""Application configuration and Windows-safe filesystem paths."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")


def _parse_origins(raw: str | None) -> list[str]:
    if not raw:
        return ["http://localhost:5173", "http://127.0.0.1:5173"]
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


@dataclass(frozen=True)
class Settings:
    """Centralized configuration loaded from environment variables."""

    backend_dir: Path = BACKEND_DIR
    data_dir: Path = BACKEND_DIR / "data"
    repos_dir: Path = BACKEND_DIR / "data" / "repos"
    chroma_dir: Path = BACKEND_DIR / "data" / "chroma"
    db_path: Path = BACKEND_DIR / "data" / "reporoast.db"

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

    clone_depth: int = 300
    max_file_size_bytes: int = 200 * 1024  # 200 KB
    max_chat_steps: int = 4
    max_roast_steps: int = 6

    def ensure_directories(self) -> None:
        """Create required local persistence directories if they do not exist."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.repos_dir.mkdir(parents=True, exist_ok=True)
        self.chroma_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
