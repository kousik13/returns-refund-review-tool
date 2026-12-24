"""Human-in-the-loop review approval, override validation, and history persistence."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from app.database.models import (
    DecisionType,
    ReviewRecordCreate,
    ReviewRecordInfo,
)
from app.database.repository import DatabaseRepository


class ReviewService:
    """Handles human approval and override persistence in SQLite."""

    def __init__(self, db_path: Path | str | None = None):
        self.repo = DatabaseRepository(db_path=db_path)

    def submit_review(
        self,
        request_id: str,
        ai_recommendation: DecisionType,
        rule_reason: str,
        final_reviewer_decision: DecisionType,
        reviewer_name: str,
        override_reason: Optional[str],
        generated_response: str,
        edited_response: str,
    ) -> ReviewRecordInfo:
        """Save reviewer approval or override with mandatory override reason check."""
        is_override = final_reviewer_decision != ai_recommendation
        cleaned_override_reason = (override_reason or "").strip()

        if is_override and not cleaned_override_reason:
            raise ValueError("Override reason is mandatory when overriding the AI recommendation.")

        review_status = "overridden" if is_override else "approved"
        payload = ReviewRecordCreate(
            request_id=request_id,
            ai_recommendation=ai_recommendation,
            rule_reason=rule_reason,
            final_reviewer_decision=final_reviewer_decision,
            reviewer_name=reviewer_name,
            override_reason=cleaned_override_reason if is_override else None,
            generated_response=generated_response,
            edited_response=edited_response,
            review_status=review_status,
        )
        return self.repo.save_review_record(payload)

    def get_history(
        self,
        decision_filter: Optional[str] = None,
        order_id_filter: Optional[str] = None,
    ) -> list[ReviewRecordInfo]:
        return self.repo.list_review_history(
            decision_filter=decision_filter,
            order_id_filter=order_id_filter,
        )
