"""Groq LLM response generation, validation, contradiction rejection, and error handling tests."""

from __future__ import annotations

import json
from types import SimpleNamespace

from app.database.models import (
    CustomerInfo,
    OrderInfo,
    OrderItemInfo,
    PolicyClause,
    PolicyVersionInfo,
    ReturnRequestInfo,
    RuleEvaluationResult,
)
from app.services.response_service import ResponseService, validate_llm_response


def _fixtures(decision: str = "ELIGIBLE", delivery_date: str | None = "2026-12-12"):
    order = OrderInfo(
        order_id="ORD-1001",
        customer=CustomerInfo(customer_id="C1", customer_name="Aarav Mehta", region="US"),
        purchase_date="2026-12-02",
        delivery_date=delivery_date,
        purchase_channel="Web",
        region="US",
        items=[
            OrderItemInfo(
                item_id=1,
                product_id="P1",
                product_name="AeroSound Headphones",
                category="Electronics",
                is_returnable=True,
                quantity=1,
                unit_price=249.99,
            )
        ],
    )
    policy = PolicyVersionInfo(
        policy_id="POL-V3-US-WEB",
        version="3.0",
        effective_from="2026-12-01",
        effective_until=None,
        region="US",
        purchase_channel="Web",
        allowed_return_days=14,
    )
    clauses = [
        PolicyClause(
            policy_id="POL-V3-US-WEB",
            policy_version="3.0",
            effective_from="2026-12-01",
            effective_until=None,
            region="US",
            purchase_channel="Web",
            clause_id="POLICY-V3-US-WEB-CLAUSE-01",
            source_document="policy_v3_us_web.md",
            text="14 calendar day return window from delivery date.",
        )
    ]
    req = ReturnRequestInfo(
        request_id="REQ-2001",
        order_id="ORD-1001",
        customer_message="Headphones did not fit comfortably.",
        request_date="2026-12-20",
        product_condition="unopened",
        purchase_proof_available=True,
        packaging_available=True,
    )
    rule_result = RuleEvaluationResult(
        decision=decision,  # type: ignore[arg-type]
        reason=f"Rule outcome is {decision}.",
        days_since_delivery=8 if delivery_date else None,
        allowed_return_days=14,
        delivery_date=delivery_date,
        policy_version="3.0",
        evidence_status="complete" if delivery_date else "pending_delivery_confirmation",
        applicable_clause_ids=["POLICY-V3-US-WEB-CLAUSE-01"],
    )
    return order, policy, clauses, req, rule_result


class _StubClient:
    def __init__(self, payloads: list[str]):
        self._payloads = list(payloads)
        self.calls = 0

        outer = self

        class _Completions:
            def create(self, **kwargs):
                idx = min(outer.calls, len(outer._payloads) - 1)
                outer.calls += 1
                text = outer._payloads[idx]
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content=text))]
                )

        self.chat = SimpleNamespace(completions=_Completions())


def test_valid_responses_for_all_three_decisions() -> None:
    for decision, reply in [
        ("ELIGIBLE", "Hello Aarav, your return request meets the 14-day policy criteria for review approval."),
        ("NOT_ELIGIBLE", "Hello Aarav, unfortunately order ORD-1001 does not qualify under our return policy."),
        ("MANUAL_REVIEW", "Hello Aarav, your return request is under specialist review. Please share delivery confirmation."),
    ]:
        order, policy, clauses, req, rule_res = _fixtures(
            decision=decision,
            delivery_date=None if decision == "MANUAL_REVIEW" else "2026-12-12",
        )
        payload = json.dumps(
            {
                "decision": decision,
                "explanation": f"Aligned with {decision}.",
                "customer_reply": reply,
                "policy_references": ["POLICY-V3-US-WEB-CLAUSE-01"],
            }
        )
        svc = ResponseService(api_key="test-key", client=_StubClient([payload]))
        out = svc.generate_response(order, policy, clauses, req, rule_res, allow_offline_fallback=False)
        assert out.decision == decision
        assert out.is_offline_template is False
        assert out.policy_references == ["POLICY-V3-US-WEB-CLAUSE-01"]


def test_contradictory_response_rejected_and_corrected() -> None:
    order, policy, clauses, req, rule_res = _fixtures(decision="NOT_ELIGIBLE")
    contradictory = json.dumps(
        {
            "decision": "ELIGIBLE",
            "explanation": "Approved anyway.",
            "customer_reply": "Great news! Your refund has been approved and processed!",
            "policy_references": ["POLICY-V3-US-WEB-CLAUSE-01"],
        }
    )
    corrected = json.dumps(
        {
            "decision": "NOT_ELIGIBLE",
            "explanation": "Follows Python rule decision NOT_ELIGIBLE.",
            "customer_reply": "Hello Aarav, your order is not eligible for return under Policy v3.0.",
            "policy_references": ["POLICY-V3-US-WEB-CLAUSE-01"],
        }
    )
    stub = _StubClient([contradictory, corrected])
    svc = ResponseService(api_key="test-key", client=stub)
    out = svc.generate_response(order, policy, clauses, req, rule_res, allow_offline_fallback=False)
    assert stub.calls == 2
    assert out.decision == "NOT_ELIGIBLE"
    assert "approved" not in out.customer_reply.lower()


def test_persistent_invalid_llm_output_falls_back_to_labeled_safe_template() -> None:
    order, policy, clauses, req, rule_res = _fixtures(decision="MANUAL_REVIEW", delivery_date=None)
    stub = _StubClient(["NOT-JSON", "STILL-NOT-JSON", "BAD", "BAD"])
    svc = ResponseService(api_key="test-key", client=stub)
    out = svc.generate_response(order, policy, clauses, req, rule_res, allow_offline_fallback=True)
    assert out.decision == "MANUAL_REVIEW"
    assert out.is_offline_template is True
    assert "[OFFLINE TEMPLATE" in out.explanation


def test_validate_llm_response_catches_refund_processed_claim() -> None:
    _, _, _, _, rule_res = _fixtures(decision="ELIGIBLE")
    ok, errs = validate_llm_response(
        {
            "decision": "ELIGIBLE",
            "explanation": "Eligible under policy.",
            "customer_reply": "Your refund has been processed and sent to your card.",
            "policy_references": ["POLICY-V3-US-WEB-CLAUSE-01"],
        },
        rule_res,
        ["POLICY-V3-US-WEB-CLAUSE-01"],
    )
    assert ok is False
    assert any("processed" in err.lower() for err in errs)
