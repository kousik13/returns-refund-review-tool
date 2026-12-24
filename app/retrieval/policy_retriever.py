"""Version-, region-, and channel-scoped policy clause retrieval using FAISS."""

from __future__ import annotations

from pathlib import Path
from typing import Optional
from langchain_community.vectorstores import FAISS

from app.database.models import OrderInfo, PolicyClause, PolicyVersionInfo
from app.retrieval.vector_store import load_or_build_faiss_index


class PolicyRetriever:
    """Retrieves policy clauses strictly scoped to the deterministically selected policy."""

    def __init__(
        self,
        vectorstore: Optional[FAISS] = None,
        policies_dir: Path | str | None = None,
        index_path: Path | str | None = None,
    ):
        self.vectorstore = vectorstore or load_or_build_faiss_index(
            policies_dir=policies_dir,
            index_path=index_path,
        )

    def retrieve_clauses(
        self,
        order: OrderInfo,
        policy: Optional[PolicyVersionInfo],
        customer_message: str,
        top_k: int = 4,
    ) -> list[PolicyClause]:
        """Search FAISS strictly within the selected policy_id, version, region, and channel."""
        if policy is None:
            return []

        categories = ", ".join(sorted({item.category for item in order.items})) or "general"
        product_names = ", ".join(item.product_name for item in order.items) or "item"
        query_text = (
            f"Return request for {categories} ({product_names}). "
            f"Region: {order.region}. Channel: {order.purchase_channel}. "
            f"Customer message: {customer_message}"
        )

        metadata_filter = {
            "policy_id": policy.policy_id,
            "policy_version": policy.version,
            "region": policy.region,
            "purchase_channel": policy.purchase_channel,
        }

        total_vectors = getattr(self.vectorstore.index, "ntotal", 100) or 100
        results = self.vectorstore.similarity_search_with_score(
            query_text,
            k=top_k,
            filter=metadata_filter,
            fetch_k=max(100, int(total_vectors)),
        )

        clauses: list[PolicyClause] = []
        seen_clause_ids: set[str] = set()
        for doc, score in results:
            meta = doc.metadata or {}
            # Strict post-filter guard so similarity can never leak another policy version/scope.
            if (
                meta.get("policy_id") != policy.policy_id
                or meta.get("policy_version") != policy.version
                or str(meta.get("region", "")).upper() != policy.region.upper()
                or str(meta.get("purchase_channel", "")).upper() != policy.purchase_channel.upper()
            ):
                continue

            clause_id = str(meta.get("clause_id", ""))
            if clause_id in seen_clause_ids:
                continue
            seen_clause_ids.add(clause_id)

            clauses.append(
                PolicyClause(
                    policy_id=str(meta["policy_id"]),
                    policy_version=str(meta["policy_version"]),
                    effective_from=str(meta.get("effective_from", "")),
                    effective_until=meta.get("effective_until"),
                    region=str(meta["region"]),
                    purchase_channel=str(meta["purchase_channel"]),
                    clause_id=clause_id,
                    source_document=str(meta.get("source_document", "")),
                    text=doc.page_content.strip(),
                    score=round(float(score), 4),
                )
            )

        return clauses
