"""Groq LLM customer-response generation and deterministic validation service."""

from __future__ import annotations

import json
import re
from typing import Any, Optional
from groq import APIConnectionError, APIStatusError, AuthenticationError, Groq, RateLimitError

from app.config.settings import get_settings
from app.database.models import (
    DecisionType,
    LLMResponseOutput,
    OrderInfo,
    PolicyClause,
    PolicyVersionInfo,
    ReturnRequestInfo,
    RuleEvaluationResult,
)

RESPONSE_JSON_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "decision": {
            "type": "string",
            "enum": ["ELIGIBLE", "NOT_ELIGIBLE", "MANUAL_REVIEW"],
        },
        "explanation": {"type": "string"},
        "customer_reply": {"type": "string"},
        "policy_references": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["decision", "explanation", "customer_reply", "policy_references"],
}

SYSTEM_PROMPT = """You are a customer support drafting assistant for an e-commerce Returns & Refund Review Tool.

Rules you MUST NEVER violate:
1. Treat the verified order record, retrieved policy clauses, and Python rule-engine decision as authoritative truth.
2. NEVER change, question, or override the Python decision.
3. NEVER invent missing delivery dates, order items, or policy clauses.
4. NEVER claim a refund has already been processed, issued, or paid out.
5. NEVER claim a return or refund is approved/eligible when the Python decision is NOT_ELIGIBLE or MANUAL_REVIEW.
6. When the Python decision is MANUAL_REVIEW, politely explain that the request is queued for specialist review and specifically ask for any missing information or evidence (such as delivery confirmation, proof of purchase, or original packaging).
7. When the Python decision is NOT_ELIGIBLE, politely decline automated return eligibility, state the exact rule/policy reason, and avoid promising a refund.
8. When the Python decision is ELIGIBLE, confirm that the return request meets the return policy criteria for review approval (without claiming payment has already been issued).
9. Keep customer_reply polite, clear, concise, and free of internal database IDs unless helpful (like Order ID).
10. Return ONLY valid JSON matching the schema."""

_REFUND_PROCESSED_PATTERNS = (
    r"\brefund\s+(?:has\s+been|was|is)\s+(?:processed|issued|credited|sent)\b",
    r"\bwe\s+(?:have|just)\s+(?:processed|issued|sent)\s+(?:your|the)\s+refund\b",
    r"\bpayment\s+has\s+been\s+refunded\b",
)
_APPROVED_CLAIM_PATTERNS = (
    r"\byour\s+(?:return|refund)\s+(?:request\s+)?is\s+(?:eligible|approved)\b",
    r"\b(?:return|refund)\s+has\s+been\s+approved\b",
    r"\bwe\s+(?:are\s+pleased\s+to\s+)?approve\s+your\s+(?:return|refund)\b",
    r"\bqualifies\s+for\s+(?:a\s+full\s+)?refund\b",
    r"\byou\s+are\s+eligible\s+for\s+(?:a\s+)?(?:return|refund)\b",
)
_DENIED_CLAIM_PATTERNS = (
    r"\bnot\s+eligible\s+for\s+(?:a\s+)?(?:return|refund)\b",
    r"\bcannot\s+(?:approve|accept|process)\s+(?:your|this)\s+(?:return|refund)\b",
    r"\boutside\s+the\s+(?:\d+-day\s+)?return\s+window\b",
    r"\breturn\s+request\s+(?:is|has\s+been)\s+(?:denied|rejected|declined)\b",
)


def _matches_any(patterns: tuple[str, ...], text: str) -> Optional[str]:
    for pat in patterns:
        match = re.search(pat, text, re.IGNORECASE)
        if match:
            return match.group(0)
    return None


def validate_llm_response(
    payload: dict[str, Any],
    rule_result: RuleEvaluationResult,
    allowed_clause_ids: list[str],
) -> tuple[bool, list[str]]:
    """Validate structured LLM response against the Python rule-engine result."""
    errors: list[str] = []
    if not isinstance(payload, dict):
        return False, ["LLM output is not a JSON object."]

    llm_decision = str(payload.get("decision", "")).strip()
    explanation = str(payload.get("explanation", "")).strip()
    customer_reply = str(payload.get("customer_reply", "")).strip()
    policy_refs = payload.get("policy_references")

    if llm_decision != rule_result.decision:
        errors.append(
            f"LLM decision '{llm_decision}' contradicts Python rule decision '{rule_result.decision}'."
        )
    if len(explanation) < 5:
        errors.append("Explanation is empty or too short.")
    if len(customer_reply) < 10:
        errors.append("Customer reply is empty or too short.")
    if not isinstance(policy_refs, list):
        errors.append("policy_references must be a list.")

    combined_text = f"{explanation}\n{customer_reply}"

    processed_hit = _matches_any(_REFUND_PROCESSED_PATTERNS, combined_text)
    if processed_hit:
        errors.append(f"Response improperly claims a refund was already processed ('{processed_hit}').")

    if rule_result.decision != "ELIGIBLE":
        approved_hit = _matches_any(_APPROVED_CLAIM_PATTERNS, combined_text)
        if approved_hit:
            errors.append(
                f"Response claims eligibility/approval ('{approved_hit}') despite decision={rule_result.decision}."
            )

    if rule_result.decision == "ELIGIBLE":
        denied_hit = _matches_any(_DENIED_CLAIM_PATTERNS, combined_text)
        if denied_hit:
            errors.append(
                f"Response claims denial/ineligibility ('{denied_hit}') despite decision=ELIGIBLE."
            )

    if rule_result.decision == "MANUAL_REVIEW" and rule_result.delivery_date is None:
        if re.search(r"\bdelivered\s+on\s+\d{4}-\d{2}-\d{2}\b", combined_text, re.IGNORECASE):
            errors.append("Response invented a delivery date when delivery_date is missing.")

    if isinstance(policy_refs, list) and allowed_clause_ids:
        unknown_refs = [ref for ref in policy_refs if ref not in allowed_clause_ids]
        if unknown_refs:
            errors.append(f"Response cited unretrieved policy references: {unknown_refs}.")

    return len(errors) == 0, errors


def build_offline_fallback_response(
    order: OrderInfo,
    rule_result: RuleEvaluationResult,
    clauses: list[PolicyClause],
    note: str,
) -> LLMResponseOutput:
    """Explicitly labeled deterministic fallback when Groq API is unavailable or invalid."""
    clause_ids = [c.clause_id for c in clauses] or rule_result.applicable_clause_ids
    customer_name = order.customer.customer_name
    product_list = ", ".join(item.product_name for item in order.items) or "your item"

    if rule_result.decision == "ELIGIBLE":
        reply = (
            f"Hello {customer_name},\n\n"
            f"Thank you for reaching out regarding order {order.order_id} ({product_list}). "
            f"Your return request meets the eligibility criteria under Policy v{rule_result.policy_version} "
            f"({rule_result.days_since_delivery} day(s) from delivery within the {rule_result.allowed_return_days}-day window). "
            "A support representative will finalize your return authorization and share next steps shortly.\n\n"
            "Best regards,\nCustomer Support"
        )
    elif rule_result.decision == "NOT_ELIGIBLE":
        reply = (
            f"Hello {customer_name},\n\n"
            f"Thank you for contacting us about order {order.order_id} ({product_list}). "
            f"Based on our review against Policy v{rule_result.policy_version or 'N/A'}, this order is not eligible for a return: "
            f"{rule_result.reason} Please let us know if you have any questions about this policy.\n\n"
            "Best regards,\nCustomer Support"
        )
    else:
        missing_detail = (
            f" Specifically, we need to verify: {rule_result.evidence_status}."
            if rule_result.evidence_status and rule_result.evidence_status != "complete"
            else ""
        )
        reply = (
            f"Hello {customer_name},\n\n"
            f"Thank you for reaching out regarding order {order.order_id} ({product_list}). "
            "Your return request has been routed for manual specialist review before a final decision can be made. "
            f"{rule_result.reason}{missing_detail} Please reply with any supporting details or documentation so we can assist you.\n\n"
            "Best regards,\nCustomer Support"
        )

    return LLMResponseOutput(
        decision=rule_result.decision,
        explanation=f"[OFFLINE TEMPLATE — {note}] {rule_result.reason}",
        customer_reply=reply,
        policy_references=clause_ids,
        is_offline_template=True,
        validation_notes=[note],
    )


class ResponseService:
    """Generates and validates customer responses using Groq (openai/gpt-oss-120b)."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        backup_model: Optional[str] = None,
        client: Optional[Any] = None,
    ):
        settings = get_settings()
        self.api_key = (api_key if api_key is not None else settings.groq_api_key).strip()
        self.model = (model or settings.groq_model).strip()
        self.backup_model = (backup_model or settings.groq_backup_model).strip()
        self._client = client

    def _get_client(self) -> Groq:
        if self._client is not None:
            return self._client
        if not self.api_key or self.api_key.startswith("your_"):
            raise ValueError("GROQ_API_KEY is not configured.")
        self._client = Groq(api_key=self.api_key)
        return self._client

    def _build_user_prompt(
        self,
        order: OrderInfo,
        policy: Optional[PolicyVersionInfo],
        clauses: list[PolicyClause],
        request: ReturnRequestInfo,
        rule_result: RuleEvaluationResult,
        corrective_feedback: Optional[str] = None,
    ) -> str:
        items_text = "; ".join(
            f"{item.product_name} (category={item.category}, qty={item.quantity}, returnable={item.is_returnable})"
            for item in order.items
        )
        clauses_text = (
            "\n".join(f"- [{c.clause_id}] ({c.source_document}): {c.text}" for c in clauses)
            if clauses
            else "No policy clauses retrieved."
        )
        policy_summary = (
            f"{policy.policy_id} (version={policy.version}, window={policy.allowed_return_days} days, "
            f"region={policy.region}, channel={policy.purchase_channel}, "
            f"effective={policy.effective_from} to {policy.effective_until or 'present'})"
            if policy
            else "None (no applicable policy found)"
        )
        correction_block = (
            f"\nCORRECTION REQUIRED FROM PREVIOUS ATTEMPT:\n{corrective_feedback}\n"
            if corrective_feedback
            else ""
        )
        return f"""VERIFIED ORDER INFORMATION:
- Order ID: {order.order_id}
- Customer Name: {order.customer.customer_name}
- Purchase Date: {order.purchase_date}
- Actual Delivery Date: {order.delivery_date or 'MISSING (NULL)'}
- Region: {order.region}
- Purchase Channel: {order.purchase_channel}
- Items: {items_text}

SELECTED POLICY:
{policy_summary}

RETRIEVED POLICY CLAUSES:
{clauses_text}

CUSTOMER RETURN REQUEST:
- Request Date: {request.request_date}
- Product Condition: {request.product_condition or 'Not specified'}
- Proof of Purchase Available: {request.purchase_proof_available}
- Original Packaging Available: {request.packaging_available}
- Customer Message: {request.customer_message}

AUTHORITATIVE PYTHON RULE ENGINE RESULT (FINAL — DO NOT OVERRIDE):
- Decision: {rule_result.decision}
- Reason: {rule_result.reason}
- Days Since Delivery: {rule_result.days_since_delivery}
- Allowed Return Days: {rule_result.allowed_return_days}
- Evidence Status: {rule_result.evidence_status}
- Failed Conditions: {rule_result.failed_conditions}
{correction_block}
Generate JSON with keys: decision (must equal "{rule_result.decision}"), explanation, customer_reply, policy_references (subset of retrieved clause IDs)."""

    def _call_groq(self, model_name: str, user_prompt: str) -> dict[str, Any]:
        client = self._get_client()
        kwargs: dict[str, Any] = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "return_review_response",
                    "strict": True,
                    "schema": RESPONSE_JSON_SCHEMA,
                },
            },
            "max_completion_tokens": 900,
        }
        if model_name.startswith("openai/gpt-oss"):
            kwargs["reasoning_effort"] = "low"

        completion = client.chat.completions.create(**kwargs)
        content = (completion.choices[0].message.content or "").strip() if completion.choices else ""
        if not content:
            raise ValueError("Groq returned an empty response.")
        return json.loads(content)

    def generate_response(
        self,
        order: OrderInfo,
        policy: Optional[PolicyVersionInfo],
        clauses: list[PolicyClause],
        request: ReturnRequestInfo,
        rule_result: RuleEvaluationResult,
        allow_offline_fallback: bool = True,
    ) -> LLMResponseOutput:
        """Generate and validate a customer response via Groq, never overriding Python's decision."""
        allowed_clause_ids = [c.clause_id for c in clauses if c.clause_id]
        models_to_try = [self.model] + (
            [self.backup_model] if self.backup_model and self.backup_model != self.model else []
        )

        if not self._client and (not self.api_key or self.api_key.startswith("your_")):
            if not allow_offline_fallback:
                raise ValueError("GROQ_API_KEY is not configured.")
            return build_offline_fallback_response(
                order,
                rule_result,
                clauses,
                note="GROQ_API_KEY not configured (offline mode)",
            )

        last_error = ""
        corrective_feedback: Optional[str] = None

        for model_name in models_to_try:
            for attempt in range(2):
                prompt = self._build_user_prompt(
                    order=order,
                    policy=policy,
                    clauses=clauses,
                    request=request,
                    rule_result=rule_result,
                    corrective_feedback=corrective_feedback,
                )
                try:
                    raw_payload = self._call_groq(model_name, prompt)
                except (AuthenticationError, RateLimitError, APIConnectionError, APIStatusError) as exc:
                    last_error = f"Groq API error ({exc.__class__.__name__})"
                    break  # Try backup model on API/rate-limit/network failures
                except (json.JSONDecodeError, ValueError, TypeError) as exc:
                    last_error = f"Invalid structured output from {model_name}: {exc}"
                    corrective_feedback = "Return strictly valid JSON matching the schema."
                    continue

                is_valid, validation_errors = validate_llm_response(
                    raw_payload, rule_result, allowed_clause_ids
                )
                if is_valid:
                    # Decision is ALWAYS populated from the authoritative Python rule engine.
                    authoritative_decision: DecisionType = rule_result.decision
                    refs = [
                        r for r in raw_payload.get("policy_references", [])
                        if not allowed_clause_ids or r in allowed_clause_ids
                    ]
                    return LLMResponseOutput(
                        decision=authoritative_decision,
                        explanation=str(raw_payload["explanation"]).strip(),
                        customer_reply=str(raw_payload["customer_reply"]).strip(),
                        policy_references=refs or allowed_clause_ids,
                        is_offline_template=False,
                        validation_notes=[],
                    )

                last_error = "; ".join(validation_errors)
                corrective_feedback = (
                    "Your previous response violated rules: "
                    + "; ".join(validation_errors)
                    + f" You MUST agree with decision={rule_result.decision}."
                )

        if not allow_offline_fallback:
            raise RuntimeError(f"Failed to produce validated Groq response: {last_error}")

        return build_offline_fallback_response(
            order,
            rule_result,
            clauses,
            note=f"Validation/API safeguard triggered ({last_error})",
        )
