"""Typed order retrieval service (no LLM-generated SQL allowed)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from app.database.models import OrderInfo, ReturnRequestInfo
from app.database.repository import DatabaseRepository


def get_order(order_id: str, db_path: Path | str | None = None) -> Optional[OrderInfo]:
    """Controlled typed lookup accepting only an order_id string.

    Uses parameterized SQL with joins across orders, customers, order_items, and products.
    Returns None if the order does not exist or order_id format is invalid.
    """
    repo = DatabaseRepository(db_path=db_path)
    return repo.get_order_by_id(order_id)


class OrderService:
    """Service wrapper for retrieving orders and return requests."""

    def __init__(self, db_path: Path | str | None = None):
        self.repo = DatabaseRepository(db_path=db_path)

    def get_order(self, order_id: str) -> Optional[OrderInfo]:
        return self.repo.get_order_by_id(order_id)

    def list_orders(self) -> list[dict]:
        return self.repo.list_orders()

    def get_latest_return_request(self, order_id: str) -> Optional[ReturnRequestInfo]:
        return self.repo.get_latest_return_request_for_order(order_id)

    def create_return_request(self, request_info: ReturnRequestInfo) -> ReturnRequestInfo:
        return self.repo.create_return_request(request_info)
