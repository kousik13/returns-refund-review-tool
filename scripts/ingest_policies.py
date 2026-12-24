"""CLI script to ingest Markdown/TXT refund policies into the local FAISS index."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config.settings import get_settings
from app.retrieval.vector_store import build_and_persist_faiss_index


def main() -> None:
    settings = get_settings()
    settings.ensure_directories()
    vs = build_and_persist_faiss_index(
        policies_dir=settings.policies_dir,
        index_path=settings.faiss_index_path,
        embedding_model_name=settings.embedding_model,
    )
    count = getattr(vs.index, "ntotal", 0)
    print(f"Persisted FAISS index at {settings.faiss_index_path} with {count} chunks.")


if __name__ == "__main__":
    main()
