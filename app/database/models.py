"""Pydantic data models shared across database, RAG, rule engine, and UI."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator


DecisionType = Literal["ELIGIBLE", "NOT_ELIGIBLE", "MANUAL_REVIEW"]


class CustomerInfo(BaseModel):
    customer_id: str
    customer_name: str
    email: Optional[str] = None
    region: str


class OrderItemInfo(BaseModel):
    item_id: int
    product_id: str
    product_name: str
    category: str
    is_returnable: bool
    quantity: int
    unit_price: float


class OrderInfo(BaseModel):
    order_id: str
    customer: CustomerInfo
    purchase_date: str
    delivery_date: Optional[str] = None
    purchase_channel: str
    region: str
    order_status: Optional[str] = None
    created_at: Optional[str] = None
    items: list[OrderItemInfo] = Field(default_factory=list)

    @property
    def total_amount(self) -> float:
        return round(sum(item.quantity * item.unit_price for item in self.items), 2)

    @property
    def primary_product(self) -> Optional[OrderItemInfo]:
        return self.items[0] if self.items else None

    @property
    def all_items_returnable(self) -> bool:
        return all(item.is_returnable for item in self.items) if self.items else False


class ReturnRequestInfo(BaseModel):
    request_id: str
    order_id: str
    customer_message: str
    request_date: str
    product_condition: Optional[str] = None
    purchase_proof_available: Optional[bool] = None
    packaging_available: Optional[bool] = None
    request_status: Optional[str] = "pending_review"
    created_at: Optional[str] = None


class PolicyVersionInfo(BaseModel):
    policy_id: str
    version: str
    effective_from: str
    effective_until: Optional[str] = None
    region: str
    purchase_channel: str
    is_active: bool = True
    allowed_return_days: int
    source_document: str = ""


class PolicyClause(BaseModel):
    policy_id: str
    policy_version: str
    effective_from: str
    effective_until: Optional[str] = None
    region: str
    purchase_channel: str
    clause_id: str
    source_document: str
    text: str
    score: Optional[float] = None


class IndividualRuleCheck(BaseModel):
    rule_name: str
    status: Literal["PASS", "FAIL", "NEEDS_REVIEW"]
    detail: str


class RuleEvaluationResult(BaseModel):
    decision: DecisionType
    reason: str
    days_since_delivery: Optional[int] = None
    allowed_return_days: Optional[int] = None
    delivery_date: Optional[str] = None
    policy_version: Optional[str] = None
    product_exception: bool = False
    evidence_status: str = "unknown"
    failed_conditions: list[str] = Field(default_factory=list)
    applicable_clause_ids: list[str] = Field(default_factory=list)
    rule_checks: list[IndividualRuleCheck] = Field(default_factory=list)


class LLMResponseOutput(BaseModel):
    decision: DecisionType
    explanation: str = Field(min_length=5)
    customer_reply: str = Field(min_length=10)
    policy_references: list[str] = Field(default_factory=list)
    is_offline_template: bool = False
    validation_notes: list[str] = Field(default_factory=list)


class ReviewRecordCreate(BaseModel):
    request_id: str
    ai_recommendation: DecisionType
    rule_reason: str
    final_reviewer_decision: DecisionType
    reviewer_name: str = Field(min_length=1)
    override_reason: Optional[str] = None
    generated_response: str
    edited_response: str
    review_status: Literal["approved", "overridden"]

    @field_validator("reviewer_name")
    @classmethod
    def strip_reviewer(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Reviewer name is required.")
        return cleaned


class ReviewRecordInfo(BaseModel):
    review_id: str
    request_id: str
    order_id: Optional[str] = None
    ai_recommendation: str
    rule_reason: Optional[str] = None
    final_reviewer_decision: Optional[str] = None
    reviewer_name: Optional[str] = None
    override_reason: Optional[str] = None
    generated_response: Optional[str] = None
    edited_response: Optional[str] = None
    review_status: Optional[str] = None
    reviewed_at: Optional[str] = None
