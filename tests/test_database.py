"""Database and order retrieval unit tests."""

from __future__ import annotations

from pathlib import Path

from app.database.repository import DatabaseRepository
from app.database.seed_data import seed_database
from app.services.order_service import get_order


def _setup_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_orders.db"
    seed_database(db_path=db_file, reset=True)
    return db_file


def test_valid_order_lookup(tmp_path: Path) -> None:
    db_file = _setup_db(tmp_path)
    order = get_order("ORD-1002", db_path=db_file)
    assert order is not None
    assert order.order_id == "ORD-1002"
    assert order.customer.customer_name == "Sophia Lin"
    assert order.purchase_date == "2026-12-02"
    assert order.delivery_date == "2026-12-03"
    assert order.purchase_channel == "Web"
    assert order.region == "US"
    assert len(order.items) == 1
    assert order.items[0].product_name == "AeroSound Noise-Canceling Headphones"


def test_invalid_order_id_returns_none(tmp_path: Path) -> None:
    db_file = _setup_db(tmp_path)
    assert get_order("ORD-9999", db_path=db_file) is None
    assert get_order("'; DROP TABLE orders; --", db_path=db_file) is None
    assert get_order("", db_path=db_file) is None


def test_missing_delivery_date_preserved_as_none(tmp_path: Path) -> None:
    db_file = _setup_db(tmp_path)
    order = get_order("ORD-1005", db_path=db_file)
    assert order is not None
    assert order.purchase_date == "2026-12-08"
    assert order.delivery_date is None


def test_multiple_order_items_retrieved(tmp_path: Path) -> None:
    db_file = _setup_db(tmp_path)
    order = get_order("ORD-1001", db_path=db_file)
    assert order is not None
    assert len(order.items) == 2
    categories = {item.category for item in order.items}
    assert categories == {"Electronics", "Books"}
    assert order.total_amount == 299.49


def test_review_record_override_requires_reason(tmp_path: Path) -> None:
    db_file = _setup_db(tmp_path)
    repo = DatabaseRepository(db_path=db_file)
    from app.database.models import ReviewRecordCreate
    import pytest

    with pytest.raises(ValueError, match="Override reason is mandatory"):
        repo.save_review_record(
            ReviewRecordCreate(
                request_id="REQ-2001",
                ai_recommendation="ELIGIBLE",
                rule_reason="Within 14 days",
                final_reviewer_decision="NOT_ELIGIBLE",
                reviewer_name="QA Reviewer",
                override_reason="",
                generated_response="Draft reply",
                edited_response="Edited reply",
                review_status="overridden",
            )
        )
