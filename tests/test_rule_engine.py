"""Deterministic rule-engine unit tests covering all mandatory scenarios."""

from __future__ import annotations

from app.database.models import (
    CustomerInfo,
    OrderInfo,
    OrderItemInfo,
    PolicyClause,
    PolicyVersionInfo,
    ReturnRequestInfo,
)
from app.services.rule_engine import evaluate_return


def _order(
    purchase_date: str = "2026-12-01",
    delivery_date: str | None = "2026-12-05",
    category: str = "Electronics",
    is_returnable: bool = True,
) -> OrderInfo:
    return OrderInfo(
        order_id="ORD-TEST",
        customer=CustomerInfo(customer_id="C1", customer_name="Test User", region="US"),
        purchase_date=purchase_date,
        delivery_date=delivery_date,
        purchase_channel="Web",
        region="US",
        items=[
            OrderItemInfo(
                item_id=1,
                product_id="P1",
                product_name="Sample Product",
                category=category,
                is_returnable=is_returnable,
                quantity=1,
                unit_price=100.0,
            )
        ],
    )


def _policy(version: str = "2.0", days: int = 10) -> PolicyVersionInfo:
    return PolicyVersionInfo(
        policy_id=f"POL-V{version[0]}-US-WEB",
        version=version,
        effective_from="2026-07-01",
        effective_until="2026-11-30" if version == "2.0" else None,
        region="US",
        purchase_channel="Web",
        allowed_return_days=days,
    )


def _clauses(policy: PolicyVersionInfo) -> list[PolicyClause]:
    return [
        PolicyClause(
            policy_id=policy.policy_id,
            policy_version=policy.version,
            effective_from=policy.effective_from,
            effective_until=policy.effective_until,
            region=policy.region,
            purchase_channel=policy.purchase_channel,
            clause_id=f"{policy.policy_id}-CLAUSE-01",
            source_document="policy.md",
            text="Sample clause",
        )
    ]


def _req(
    request_date: str = "2026-12-10",
    condition: str | None = "unopened",
    proof: bool | None = True,
    pkg: bool | None = True,
) -> ReturnRequestInfo:
    return ReturnRequestInfo(
        request_id="REQ-TEST",
        order_id="ORD-TEST",
        customer_message="Please refund this item.",
        request_date=request_date,
        product_condition=condition,
        purchase_proof_available=proof,
        packaging_available=pkg,
    )


def test_within_window_and_boundary_inclusive() -> None:
    pol = _policy("2.0", days=10)
    clauses = _clauses(pol)

    # Day 0
    res_day0 = evaluate_return(_order(delivery_date="2026-11-10"), pol, _req(request_date="2026-11-10"), clauses)
    assert res_day0.decision == "ELIGIBLE"
    assert res_day0.days_since_delivery == 0

    # Day 10 (exact boundary)
    res_day10 = evaluate_return(_order(delivery_date="2026-11-10"), pol, _req(request_date="2026-11-20"), clauses)
    assert res_day10.decision == "ELIGIBLE"
    assert res_day10.days_since_delivery == 10


def test_outside_window_not_eligible() -> None:
    pol = _policy("2.0", days=10)
    res = evaluate_return(_order(delivery_date="2026-11-09"), pol, _req(request_date="2026-11-20"), _clauses(pol))
    assert res.decision == "NOT_ELIGIBLE"
    assert res.days_since_delivery == 11


def test_non_returnable_product() -> None:
    pol = _policy("3.0", days=14)
    res = evaluate_return(
        _order(delivery_date="2026-12-15", category="Groceries", is_returnable=False),
        pol,
        _req(request_date="2026-12-16"),
        _clauses(pol),
    )
    assert res.decision == "NOT_ELIGIBLE"
    assert res.product_exception is True


def test_missing_delivery_date_triggers_manual_review() -> None:
    pol = _policy("3.0", days=14)
    res = evaluate_return(
        _order(purchase_date="2026-12-15", delivery_date=None),
        pol,
        _req(request_date="2026-12-16"),
        _clauses(pol),
    )
    assert res.decision == "MANUAL_REVIEW"
    assert res.delivery_date is None
    assert res.days_since_delivery is None


def test_missing_evidence_triggers_manual_review() -> None:
    pol = _policy("3.0", days=14)
    res = evaluate_return(
        _order(delivery_date="2026-12-10", category="Electronics"),
        pol,
        _req(request_date="2026-12-14", proof=False, pkg=False),
        _clauses(pol),
    )
    assert res.decision == "MANUAL_REVIEW"
    assert "missing" in res.evidence_status


def test_no_applicable_policy_triggers_manual_review() -> None:
    res = evaluate_return(
        _order(delivery_date="2026-12-10"),
        None,
        _req(request_date="2026-12-14"),
        [],
    )
    assert res.decision == "MANUAL_REVIEW"
    assert res.policy_version is None


def test_invalid_dates_trigger_manual_review() -> None:
    pol = _policy("3.0", days=14)
    res_bad = evaluate_return(
        _order(delivery_date="not-a-date"),
        pol,
        _req(request_date="2026-12-14"),
        _clauses(pol),
    )
    assert res_bad.decision == "MANUAL_REVIEW"

    res_before = evaluate_return(
        _order(delivery_date="2026-12-15"),
        pol,
        _req(request_date="2026-12-10"),
        _clauses(pol),
    )
    assert res_before.decision == "MANUAL_REVIEW"
