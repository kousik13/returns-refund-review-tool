"""Centralized application settings loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")


def _resolve_path(raw: str, default_rel: str) -> Path:
    path = Path(raw) if raw else Path(default_rel)
    if not path.is_absolute():
        path = BASE_DIR / path
    return path


@dataclass(frozen=True)
class Settings:
    """Immutable application settings."""

    base_dir: Path = BASE_DIR
    groq_api_key: str = os.getenv("GROQ_API_KEY", "").strip()
    groq_model: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
    groq_backup_model: str = os.getenv("GROQ_BACKUP_MODEL", "openai/gpt-oss-20b").strip()
    database_path: Path = _resolve_path(os.getenv("DATABASE_PATH", ""), "data/orders.db")
    policies_dir: Path = _resolve_path(os.getenv("POLICIES_DIR", ""), "data/policies")
    faiss_index_path: Path = _resolve_path(os.getenv("FAISS_INDEX_PATH", ""), "data/faiss_index")
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2").strip()
    app_timezone: str = os.getenv("APP_TIMEZONE", "UTC").strip()
    chunk_size: int = int(os.getenv("CHUNK_SIZE", "350"))
    chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "40"))

    def ensure_directories(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.policies_dir.mkdir(parents=True, exist_ok=True)
        self.faiss_index_path.mkdir(parents=True, exist_ok=True)


def get_settings() -> Settings:
    """Return freshly constructed settings reflecting current environment."""
    return Settings(
        groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
        groq_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip(),
        groq_backup_model=os.getenv("GROQ_BACKUP_MODEL", "openai/gpt-oss-20b").strip(),
        database_path=_resolve_path(os.getenv("DATABASE_PATH", ""), "data/orders.db"),
        policies_dir=_resolve_path(os.getenv("POLICIES_DIR", ""), "data/policies"),
        faiss_index_path=_resolve_path(os.getenv("FAISS_INDEX_PATH", ""), "data/faiss_index"),
        embedding_model=os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2").strip(),
        app_timezone=os.getenv("APP_TIMEZONE", "UTC").strip(),
        chunk_size=int(os.getenv("CHUNK_SIZE", "350")),
        chunk_overlap=int(os.getenv("CHUNK_OVERLAP", "40")),
    )
