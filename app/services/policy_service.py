"""Deterministic policy version selection and scoped FAISS clause retrieval."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from app.database.models import OrderInfo, PolicyClause, PolicyVersionInfo
from app.database.repository import DatabaseRepository
from app.retrieval.policy_retriever import PolicyRetriever


class PolicyService:
    """Selects policy deterministically by purchase_date, region, and channel."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        retriever: Optional[PolicyRetriever] = None,
        policies_dir: Path | str | None = None,
        index_path: Path | str | None = None,
    ):
        self.repo = DatabaseRepository(db_path=db_path)
        self._retriever = retriever
        self._policies_dir = policies_dir
        self._index_path = index_path

    @property
    def retriever(self) -> PolicyRetriever:
        if self._retriever is None:
            self._retriever = PolicyRetriever(
                policies_dir=self._policies_dir,
                index_path=self._index_path,
            )
        return self._retriever

    def select_applicable_policy(self, order: OrderInfo) -> Optional[PolicyVersionInfo]:
        """Select policy by order.purchase_date, order.region, and order.purchase_channel.

        Never uses request_date or current date, and never silently falls back to latest policy.
        """
        return self.repo.get_applicable_policy(
            purchase_date=order.purchase_date,
            region=order.region,
            purchase_channel=order.purchase_channel,
        )

    def get_policy_and_clauses(
        self,
        order: OrderInfo,
        customer_message: str,
        top_k: int = 4,
    ) -> tuple[Optional[PolicyVersionInfo], list[PolicyClause]]:
        """Select applicable policy and retrieve matching clauses from FAISS."""
        policy = self.select_applicable_policy(order)
        if policy is None:
            return None, []

        clauses = self.retriever.retrieve_clauses(
            order=order,
            policy=policy,
            customer_message=customer_message,
            top_k=top_k,
        )
        if clauses and not policy.source_document:
            policy = policy.model_copy(update={"source_document": clauses[0].source_document})
        return policy, clauses
