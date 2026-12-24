"""FAISS vector store builder, persistence, and loader."""

from __future__ import annotations

from pathlib import Path
from langchain_community.vectorstores import FAISS

from app.config.settings import get_settings
from app.retrieval.embeddings import get_embedding_model
from app.retrieval.ingestion import load_policy_documents


def build_and_persist_faiss_index(
    policies_dir: Path | str | None = None,
    index_path: Path | str | None = None,
    embedding_model_name: str | None = None,
) -> FAISS:
    """Ingest policy chunks, embed locally, and persist FAISS index to disk."""
    settings = get_settings()
    target_index = Path(index_path) if index_path else settings.faiss_index_path
    target_index.mkdir(parents=True, exist_ok=True)

    chunks = load_policy_documents(policies_dir=policies_dir)
    embeddings = get_embedding_model(embedding_model_name)
    vectorstore = FAISS.from_documents(chunks, embeddings)
    vectorstore.save_local(str(target_index))
    return vectorstore


def load_or_build_faiss_index(
    policies_dir: Path | str | None = None,
    index_path: Path | str | None = None,
    embedding_model_name: str | None = None,
    rebuild: bool = False,
) -> FAISS:
    """Load persisted FAISS index if present; otherwise build and persist it."""
    settings = get_settings()
    target_index = Path(index_path) if index_path else settings.faiss_index_path
    index_file = target_index / "index.faiss"
    pkl_file = target_index / "index.pkl"

    if not rebuild and index_file.exists() and pkl_file.exists():
        embeddings = get_embedding_model(embedding_model_name)
        return FAISS.load_local(
            str(target_index),
            embeddings,
            allow_dangerous_deserialization=True,
        )

    return build_and_persist_faiss_index(
        policies_dir=policies_dir,
        index_path=target_index,
        embedding_model_name=embedding_model_name,
    )
