"""Local Hugging Face sentence-transformer embeddings compatible with LangChain FAISS."""

from __future__ import annotations

from functools import lru_cache
from langchain_core.embeddings import Embeddings
from sentence_transformers import SentenceTransformer

from app.config.settings import get_settings


class LocalSentenceTransformerEmbeddings(Embeddings):
    """LangChain Embeddings wrapper backed by local SentenceTransformer."""

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2"):
        self.model_name = model_name
        short_name = model_name.replace("sentence-transformers/", "")
        try:
            self.client = SentenceTransformer(model_name)
        except Exception:
            self.client = SentenceTransformer(short_name)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self.client.encode(
            texts,
            convert_to_numpy=False,
            show_progress_bar=False,
        )
        return [
            vec.detach().cpu().tolist() if hasattr(vec, "detach") else list(vec)
            for vec in vectors
        ]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


@lru_cache(maxsize=2)
def get_embedding_model(model_name: str | None = None) -> LocalSentenceTransformerEmbeddings:
    """Cached local embedding model loader."""
    resolved_name = model_name or get_settings().embedding_model
    return LocalSentenceTransformerEmbeddings(model_name=resolved_name)
