"""Deterministic Python business rule engine for return & refund eligibility."""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from app.database.models import (
    IndividualRuleCheck,
    OrderInfo,
    PolicyClause,
    PolicyVersionInfo,
    ReturnRequestInfo,
    RuleEvaluationResult,
)

GOOD_CONDITIONS = {"unopened", "unused", "good", "new", "sealed"}
MANUAL_CONDITIONS = {"defective", "damaged", "opened_defective"}
NON_RETURNABLE_CATEGORIES = {"Groceries"}
PACKAGING_REQUIRED_CATEGORIES = {"Electronics", "Home Appliances"}


def _parse_iso_date(raw: Optional[str]) -> Optional[date]:
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        try:
            return datetime.fromisoformat(text).date()
        except ValueError:
            return None


def _clause_ids_from(
    policy: Optional[PolicyVersionInfo], retrieved_clauses: Optional[list[PolicyClause]]
) -> list[str]:
    if retrieved_clauses:
        return [c.clause_id for c in retrieved_clauses if c.clause_id]
    if policy:
        return [f"POLICY-V{policy.version.split('.')[0]}-{policy.region}-{policy.purchase_channel.upper().replace(' ', '')}-CLAUSE-01"]
    return []


def evaluate_return(
    order: Optional[OrderInfo],
    policy: Optional[PolicyVersionInfo],
    request: Optional[ReturnRequestInfo],
    retrieved_clauses: Optional[list[PolicyClause]] = None,
) -> RuleEvaluationResult:
    """Evaluate return eligibility deterministically without LLM involvement.

    Evaluation sequence:
    1. Validate order information.
    2. Check whether delivery date exists (never substitute purchase date).
    3. Check whether an applicable policy exists (and policy evidence if supplied).
    4. Check whether product(s) and category are returnable.
    5. Calculate calendar days since actual delivery.
    6. Evaluate inclusive return window (request_date - delivery_date <= allowed_return_days).
    7. Check product condition.
    8. Check required evidence (purchase proof & packaging where required).
    9. Produce final ELIGIBLE / NOT_ELIGIBLE / MANUAL_REVIEW recommendation.
    """
    rule_checks: list[IndividualRuleCheck] = []
    failed_conditions: list[str] = []
    clause_ids = _clause_ids_from(policy, retrieved_clauses)

    # 1. Validate order & request
    if order is None or not order.items:
        failed_conditions.append("Invalid or incomplete order information.")
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Order Validation",
                status="FAIL",
                detail="Order record or line items are missing.",
            )
        )
        return RuleEvaluationResult(
            decision="MANUAL_REVIEW",
            reason="Order information is incomplete or invalid; manual verification required.",
            policy_version=policy.version if policy else None,
            evidence_status="incomplete",
            failed_conditions=failed_conditions,
            applicable_clause_ids=clause_ids,
            rule_checks=rule_checks,
        )

    if request is None:
        failed_conditions.append("Missing return request payload.")
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Request Validation",
                status="FAIL",
                detail="Return request details were not supplied.",
            )
        )
        return RuleEvaluationResult(
            decision="MANUAL_REVIEW",
            reason="Return request information is missing; manual verification required.",
            delivery_date=order.delivery_date,
            policy_version=policy.version if policy else None,
            evidence_status="incomplete",
            failed_conditions=failed_conditions,
            applicable_clause_ids=clause_ids,
            rule_checks=rule_checks,
        )

    rule_checks.append(
        IndividualRuleCheck(
            rule_name="Order Validation",
            status="PASS",
            detail=f"Verified order {order.order_id} with {len(order.items)} item(s).",
        )
    )

    # 2. Check delivery date (NEVER substitute purchase_date)
    if not order.delivery_date:
        failed_conditions.append("Missing actual delivery date.")
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Delivery Date Check",
                status="NEEDS_REVIEW",
                detail="Delivery date is NULL. Purchase date cannot be substituted.",
            )
        )
        return RuleEvaluationResult(
            decision="MANUAL_REVIEW",
            reason="Actual delivery date is missing; cannot compute return window. Escalating for manual carrier verification.",
            days_since_delivery=None,
            allowed_return_days=policy.allowed_return_days if policy else None,
            delivery_date=None,
            policy_version=policy.version if policy else None,
            product_exception=not order.all_items_returnable,
            evidence_status="pending_delivery_confirmation",
            failed_conditions=failed_conditions,
            applicable_clause_ids=clause_ids,
            rule_checks=rule_checks,
        )

    delivery_dt = _parse_iso_date(order.delivery_date)
    request_dt = _parse_iso_date(request.request_date)
    if delivery_dt is None or request_dt is None:
        failed_conditions.append("Invalid delivery_date or request_date format.")
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Date Parsing",
                status="NEEDS_REVIEW",
                detail=f"Could not parse delivery_date={order.delivery_date!r} or request_date={request.request_date!r}.",
            )
        )
        return RuleEvaluationResult(
            decision="MANUAL_REVIEW",
            reason="Date format is invalid; cannot compute return window reliably.",
            delivery_date=order.delivery_date,
            policy_version=policy.version if policy else None,
            evidence_status="invalid_dates",
            failed_conditions=failed_conditions,
            applicable_clause_ids=clause_ids,
            rule_checks=rule_checks,
        )

    if request_dt < delivery_dt:
        failed_conditions.append("Request date precedes delivery date.")
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Delivery Date Check",
                status="NEEDS_REVIEW",
                detail=f"Request date ({request_dt}) is earlier than delivery date ({delivery_dt}).",
            )
        )
        return RuleEvaluationResult(
            decision="MANUAL_REVIEW",
            reason="Return request date precedes recorded delivery date; manual review required.",
            days_since_delivery=(request_dt - delivery_dt).days,
            allowed_return_days=policy.allowed_return_days if policy else None,
            delivery_date=delivery_dt.isoformat(),
            policy_version=policy.version if policy else None,
            evidence_status="date_mismatch",
            failed_conditions=failed_conditions,
            applicable_clause_ids=clause_ids,
            rule_checks=rule_checks,
        )

    days_since_delivery = (request_dt - delivery_dt).days
    rule_checks.append(
        IndividualRuleCheck(
            rule_name="Delivery Date Check",
            status="PASS",
            detail=f"Confirmed delivery on {delivery_dt.isoformat()} ({days_since_delivery} day(s) before request).",
        )
    )

    # 3. Check applicable policy & retrieved policy evidence
    if policy is None:
        failed_conditions.append("No applicable policy for purchase date, region, and channel.")
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Policy Applicability",
                status="NEEDS_REVIEW",
                detail=(
                    f"No active policy covers purchase_date={order.purchase_date}, "
                    f"region={order.region}, channel={order.purchase_channel}."
                ),
            )
        )
        return RuleEvaluationResult(
            decision="MANUAL_REVIEW",
            reason=(
                f"No active return policy covers purchase date {order.purchase_date}, "
                f"region {order.region}, and channel {order.purchase_channel}."
            ),
            days_since_delivery=days_since_delivery,
            allowed_return_days=None,
            delivery_date=delivery_dt.isoformat(),
            policy_version=None,
            product_exception=not order.all_items_returnable,
            evidence_status="no_policy",
            failed_conditions=failed_conditions,
            applicable_clause_ids=[],
            rule_checks=rule_checks,
        )

    if retrieved_clauses is not None and len(retrieved_clauses) == 0:
        failed_conditions.append("Policy clauses could not be retrieved from vector index.")
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Policy Evidence Retrieval",
                status="NEEDS_REVIEW",
                detail=f"No clauses retrieved for policy {policy.policy_id} (v{policy.version}).",
            )
        )
        return RuleEvaluationResult(
            decision="MANUAL_REVIEW",
            reason="Applicable policy was identified, but supporting clauses could not be retrieved; routing to manual review.",
            days_since_delivery=days_since_delivery,
            allowed_return_days=policy.allowed_return_days,
            delivery_date=delivery_dt.isoformat(),
            policy_version=policy.version,
            product_exception=not order.all_items_returnable,
            evidence_status="missing_policy_evidence",
            failed_conditions=failed_conditions,
            applicable_clause_ids=[],
            rule_checks=rule_checks,
        )

    rule_checks.append(
        IndividualRuleCheck(
            rule_name="Policy Applicability",
            status="PASS",
            detail=f"Matched {policy.policy_id} (v{policy.version}, {policy.allowed_return_days}-day window).",
        )
    )

    # 4. Check product returnability & category restrictions
    non_returnable_items = [
        item for item in order.items
        if (not item.is_returnable) or (item.category in NON_RETURNABLE_CATEGORIES)
    ]
    condition_norm = (request.product_condition or "").strip().lower()
    beauty_opened = any(item.category == "Beauty and Personal Care" for item in order.items) and condition_norm == "opened"
    product_exception = bool(non_returnable_items or beauty_opened)

    if non_returnable_items:
        names = ", ".join(item.product_name for item in non_returnable_items)
        failed_conditions.append(f"Non-returnable item(s): {names}.")
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Product Returnability",
                status="FAIL",
                detail=f"Item(s) marked non-returnable or restricted category: {names}.",
            )
        )
    elif beauty_opened:
        failed_conditions.append("Opened Beauty and Personal Care product is non-returnable.")
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Product Returnability",
                status="FAIL",
                detail="Beauty and Personal Care items cannot be returned once opened.",
            )
        )
    else:
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Product Returnability",
                status="PASS",
                detail="All order items are returnable under policy.",
            )
        )

    # 5 & 6. Return window check (inclusive: Day 0 .. allowed_return_days)
    within_window = days_since_delivery <= policy.allowed_return_days
    if within_window:
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Return Window",
                status="PASS",
                detail=f"{days_since_delivery} day(s) since delivery <= {policy.allowed_return_days}-day inclusive window.",
            )
        )
    else:
        failed_conditions.append(
            f"Outside {policy.allowed_return_days}-day return window ({days_since_delivery} days since delivery)."
        )
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Return Window",
                status="FAIL",
                detail=f"{days_since_delivery} day(s) since delivery exceeds {policy.allowed_return_days}-day limit.",
            )
        )

    # 7. Product condition check
    condition_needs_review = False
    condition_fail = False
    if not condition_norm:
        condition_needs_review = True
        failed_conditions.append("Product condition not provided.")
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Product Condition",
                status="NEEDS_REVIEW",
                detail="Product condition was not specified.",
            )
        )
    elif condition_norm in GOOD_CONDITIONS:
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Product Condition",
                status="PASS",
                detail=f"Reported condition '{condition_norm}' meets resalable requirements.",
            )
        )
    elif condition_norm in MANUAL_CONDITIONS:
        condition_needs_review = True
        failed_conditions.append(f"Condition '{condition_norm}' requires inspection.")
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Product Condition",
                status="NEEDS_REVIEW",
                detail=f"Condition '{condition_norm}' requires manual defect/damage verification.",
            )
        )
    elif condition_norm == "opened" and not beauty_opened:
        condition_needs_review = True
        failed_conditions.append("Opened item requires condition inspection.")
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Product Condition",
                status="NEEDS_REVIEW",
                detail="Item reported as opened; manual inspection required.",
            )
        )
    else:
        if not beauty_opened:
            condition_fail = True
            failed_conditions.append(f"Unacceptable product condition '{condition_norm}'.")
            rule_checks.append(
                IndividualRuleCheck(
                    rule_name="Product Condition",
                    status="FAIL",
                    detail=f"Condition '{condition_norm}' does not meet return criteria.",
                )
            )

    # 8. Required evidence check
    requires_packaging = any(item.category in PACKAGING_REQUIRED_CATEGORIES for item in order.items)
    missing_evidence: list[str] = []
    if request.purchase_proof_available is not True:
        missing_evidence.append("proof of purchase")
    if requires_packaging and request.packaging_available is not True:
        missing_evidence.append("original manufacturer packaging")

    if missing_evidence:
        evidence_status = f"missing: {', '.join(missing_evidence)}"
        failed_conditions.append(f"Missing required evidence ({', '.join(missing_evidence)}).")
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Required Evidence",
                status="NEEDS_REVIEW",
                detail=f"Missing required evidence: {', '.join(missing_evidence)}.",
            )
        )
    else:
        evidence_status = "complete"
        rule_checks.append(
            IndividualRuleCheck(
                rule_name="Required Evidence",
                status="PASS",
                detail="Proof of purchase and required packaging verified.",
            )
        )

    # 9. Final deterministic decision
    if product_exception or not within_window or condition_fail:
        reasons = []
        if product_exception:
            reasons.append("non-returnable product/category restriction")
        if not within_window:
            reasons.append(
                f"requested {days_since_delivery} days after delivery, outside the {policy.allowed_return_days}-day window (Policy v{policy.version})"
            )
        if condition_fail:
            reasons.append(f"ineligible condition ({condition_norm})")
        return RuleEvaluationResult(
            decision="NOT_ELIGIBLE",
            reason="Not eligible for return: " + "; ".join(reasons) + ".",
            days_since_delivery=days_since_delivery,
            allowed_return_days=policy.allowed_return_days,
            delivery_date=delivery_dt.isoformat(),
            policy_version=policy.version,
            product_exception=product_exception,
            evidence_status=evidence_status,
            failed_conditions=failed_conditions,
            applicable_clause_ids=clause_ids,
            rule_checks=rule_checks,
        )

    if missing_evidence or condition_needs_review:
        return RuleEvaluationResult(
            decision="MANUAL_REVIEW",
            reason=(
                "Manual review required under Policy v"
                f"{policy.version}: " + "; ".join(failed_conditions)
            ),
            days_since_delivery=days_since_delivery,
            allowed_return_days=policy.allowed_return_days,
            delivery_date=delivery_dt.isoformat(),
            policy_version=policy.version,
            product_exception=False,
            evidence_status=evidence_status,
            failed_conditions=failed_conditions,
            applicable_clause_ids=clause_ids,
            rule_checks=rule_checks,
        )

    return RuleEvaluationResult(
        decision="ELIGIBLE",
        reason=(
            f"Eligible under Policy v{policy.version} ({policy.policy_id}): "
            f"{days_since_delivery} day(s) since delivery is within the {policy.allowed_return_days}-day window, "
            "all items are returnable, condition is acceptable, and required evidence is complete."
        ),
        days_since_delivery=days_since_delivery,
        allowed_return_days=policy.allowed_return_days,
        delivery_date=delivery_dt.isoformat(),
        policy_version=policy.version,
        product_exception=False,
        evidence_status=evidence_status,
        failed_conditions=[],
        applicable_clause_ids=clause_ids,
        rule_checks=rule_checks,
    )
