"""Policy version selection and metadata-filtered FAISS retrieval tests."""

from __future__ import annotations

from pathlib import Path

from app.config.settings import get_settings
from app.database.models import CustomerInfo, OrderInfo, OrderItemInfo
from app.database.seed_data import seed_database
from app.retrieval.vector_store import build_and_persist_faiss_index
from app.services.order_service import get_order
from app.services.policy_service import PolicyService


def _make_order(purchase_date: str, region: str, channel: str) -> OrderInfo:
    return OrderInfo(
        order_id="ORD-CUSTOM",
        customer=CustomerInfo(customer_id="C1", customer_name="Test User", region=region),
        purchase_date=purchase_date,
        delivery_date=purchase_date,
        purchase_channel=channel,
        region=region,
        items=[
            OrderItemInfo(
                item_id=1,
                product_id="P1",
                product_name="Test Product",
                category="Electronics",
                is_returnable=True,
                quantity=1,
                unit_price=100.0,
            )
        ],
    )


def test_policy_version_effective_date_boundaries(tmp_path: Path) -> None:
    db_file = tmp_path / "orders.db"
    seed_database(db_path=db_file, reset=True)
    service = PolicyService(db_path=db_file)

    # Boundary v1.0
    p_v1_start = service.select_applicable_policy(_make_order("2026-01-01", "US", "Web"))
    p_v1_end = service.select_applicable_policy(_make_order("2026-06-30", "US", "Web"))
    assert p_v1_start is not None and p_v1_start.version == "1.0" and p_v1_start.allowed_return_days == 7
    assert p_v1_end is not None and p_v1_end.version == "1.0"

    # Boundary v2.0
    p_v2_start = service.select_applicable_policy(_make_order("2026-07-01", "US", "Web"))
    p_v2_end = service.select_applicable_policy(_make_order("2026-11-30", "US", "Web"))
    assert p_v2_start is not None and p_v2_start.version == "2.0" and p_v2_start.allowed_return_days == 10
    assert p_v2_end is not None and p_v2_end.version == "2.0"

    # Boundary v3.0 (open-ended)
    p_v3_start = service.select_applicable_policy(_make_order("2026-12-01", "US", "Web"))
    p_v3_future = service.select_applicable_policy(_make_order("2027-04-15", "US", "Web"))
    assert p_v3_start is not None and p_v3_start.version == "3.0" and p_v3_start.allowed_return_days == 14
    assert p_v3_future is not None and p_v3_future.version == "3.0"


def test_region_and_channel_filtering_no_fallback(tmp_path: Path) -> None:
    db_file = tmp_path / "orders.db"
    seed_database(db_path=db_file, reset=True)
    service = PolicyService(db_path=db_file)

    assert service.select_applicable_policy(_make_order("2026-12-10", "APAC", "Web")) is None
    assert service.select_applicable_policy(_make_order("2026-12-10", "US", "In-Store")) is None
    assert service.select_applicable_policy(_make_order("2025-12-31", "US", "Web")) is None
    assert service.select_applicable_policy(_make_order("2026-05-01", "UK", "Web")) is None


def test_faiss_retrieval_respects_policy_scope(tmp_path: Path) -> None:
    db_file = tmp_path / "orders.db"
    seed_database(db_path=db_file, reset=True)
    settings = get_settings()
    index_dir = tmp_path / "faiss_idx"
    build_and_persist_faiss_index(
        policies_dir=settings.policies_dir,
        index_path=index_dir,
        embedding_model_name=settings.embedding_model,
    )

    service = PolicyService(
        db_path=db_file,
        policies_dir=settings.policies_dir,
        index_path=index_dir,
    )

    # ORD-1021 purchased Nov 28, 2026 (EU Web -> Policy v2.0), even though requested in Dec 2026
    order_v2 = get_order("ORD-1021", db_path=db_file)
    assert order_v2 is not None
    policy, clauses = service.get_policy_and_clauses(order_v2, "Want to return air purifier.", top_k=4)
    assert policy is not None
    assert policy.policy_id == "POL-V2-EU-WEB"
    assert len(clauses) > 0
    assert all(c.policy_id == "POL-V2-EU-WEB" and c.policy_version == "2.0" for c in clauses)
    assert all(c.region == "EU" and c.purchase_channel == "Web" for c in clauses)
