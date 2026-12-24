"""Parameterized SQLite repository operations."""

from __future__ import annotations

import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.database.connection import db_session
from app.database.models import (
    CustomerInfo,
    OrderInfo,
    OrderItemInfo,
    PolicyVersionInfo,
    ReturnRequestInfo,
    ReviewRecordCreate,
    ReviewRecordInfo,
)

ORDER_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{3,40}$")

RETURN_WINDOW_BY_VERSION: dict[str, int] = {
    "1.0": 7,
    "2.0": 10,
    "3.0": 14,
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def validate_order_id(order_id: str) -> str:
    """Validate order ID format cleanly before querying."""
    if not isinstance(order_id, str):
        raise ValueError("Order ID must be a string.")
    cleaned = order_id.strip().upper()
    if not cleaned or not ORDER_ID_PATTERN.match(cleaned):
        raise ValueError("Invalid Order ID format.")
    return cleaned


class DatabaseRepository:
    """Safe, parameterized SQLite data access layer."""

    def __init__(self, db_path: Path | str | None = None):
        self.db_path = db_path

    def get_order_by_id(self, order_id: str) -> Optional[OrderInfo]:
        """Retrieve order with joined customer and order_items/product info.

        Returns None if order does not exist or order_id format is invalid.
        Never substitutes purchase_date for missing delivery_date.
        """
        try:
            cleaned_id = validate_order_id(order_id)
        except ValueError:
            return None

        try:
            with db_session(self.db_path) as conn:
                order_row = conn.execute(
                    """
                    SELECT
                        o.order_id,
                        o.purchase_date,
                        o.delivery_date,
                        o.purchase_channel,
                        o.region,
                        o.order_status,
                        o.created_at,
                        c.customer_id,
                        c.customer_name,
                        c.email,
                        c.region AS customer_region
                    FROM orders o
                    JOIN customers c ON o.customer_id = c.customer_id
                    WHERE UPPER(o.order_id) = ?
                    """,
                    (cleaned_id,),
                ).fetchone()

                if not order_row:
                    return None

                item_rows = conn.execute(
                    """
                    SELECT
                        oi.item_id,
                        oi.product_id,
                        oi.quantity,
                        oi.unit_price,
                        p.product_name,
                        p.category,
                        p.is_returnable
                    FROM order_items oi
                    JOIN products p ON oi.product_id = p.product_id
                    WHERE oi.order_id = ?
                    ORDER BY oi.item_id ASC
                    """,
                    (order_row["order_id"],),
                ).fetchall()

                items = [
                    OrderItemInfo(
                        item_id=row["item_id"],
                        product_id=row["product_id"],
                        product_name=row["product_name"],
                        category=row["category"],
                        is_returnable=bool(row["is_returnable"]),
                        quantity=row["quantity"],
                        unit_price=float(row["unit_price"]),
                    )
                    for row in item_rows
                ]

                customer = CustomerInfo(
                    customer_id=order_row["customer_id"],
                    customer_name=order_row["customer_name"],
                    email=order_row["email"],
                    region=order_row["customer_region"],
                )

                return OrderInfo(
                    order_id=order_row["order_id"],
                    customer=customer,
                    purchase_date=order_row["purchase_date"],
                    delivery_date=order_row["delivery_date"],
                    purchase_channel=order_row["purchase_channel"],
                    region=order_row["region"],
                    order_status=order_row["order_status"],
                    created_at=order_row["created_at"],
                    items=items,
                )
        except sqlite3.Error as exc:
            raise RuntimeError("Database error while retrieving order.") from exc

    def list_orders(self) -> list[dict]:
        """Return lightweight order summary list for dashboard quick selection."""
        with db_session(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT
                    o.order_id,
                    c.customer_name,
                    o.purchase_date,
                    o.delivery_date,
                    o.purchase_channel,
                    o.region,
                    o.order_status
                FROM orders o
                JOIN customers c ON o.customer_id = c.customer_id
                ORDER BY o.order_id ASC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def get_latest_return_request_for_order(self, order_id: str) -> Optional[ReturnRequestInfo]:
        """Fetch latest seeded or submitted return request for an order, if any."""
        try:
            cleaned_id = validate_order_id(order_id)
        except ValueError:
            return None

        with db_session(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT *
                FROM return_requests
                WHERE UPPER(order_id) = ?
                ORDER BY created_at DESC, request_id DESC
                LIMIT 1
                """,
                (cleaned_id,),
            ).fetchone()
            if not row:
                return None
            return ReturnRequestInfo(
                request_id=row["request_id"],
                order_id=row["order_id"],
                customer_message=row["customer_message"],
                request_date=row["request_date"],
                product_condition=row["product_condition"],
                purchase_proof_available=(
                    None if row["purchase_proof_available"] is None else bool(row["purchase_proof_available"])
                ),
                packaging_available=(
                    None if row["packaging_available"] is None else bool(row["packaging_available"])
                ),
                request_status=row["request_status"],
                created_at=row["created_at"],
            )

    def create_return_request(self, request_info: ReturnRequestInfo) -> ReturnRequestInfo:
        """Persist a new return request (or reuse if request_id already exists)."""
        with db_session(self.db_path) as conn:
            existing = conn.execute(
                "SELECT request_id FROM return_requests WHERE request_id = ?",
                (request_info.request_id,),
            ).fetchone()
            if existing:
                return request_info

            created_at = request_info.created_at or utc_now_iso()
            conn.execute(
                """
                INSERT INTO return_requests (
                    request_id, order_id, customer_message, request_date,
                    product_condition, purchase_proof_available, packaging_available,
                    request_status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    request_info.request_id,
                    request_info.order_id,
                    request_info.customer_message,
                    request_info.request_date,
                    request_info.product_condition,
                    None if request_info.purchase_proof_available is None else int(request_info.purchase_proof_available),
                    None if request_info.packaging_available is None else int(request_info.packaging_available),
                    request_info.request_status or "pending_review",
                    created_at,
                ),
            )
        return request_info

    def get_applicable_policy(
        self, purchase_date: str, region: str, purchase_channel: str
    ) -> Optional[PolicyVersionInfo]:
        """Select policy deterministically by purchase_date, region, and channel.

        Never silently falls back to the latest policy when no row matches.
        """
        with db_session(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT policy_id, version, effective_from, effective_until, region, purchase_channel, is_active
                FROM policy_versions
                WHERE is_active = 1
                  AND UPPER(region) = UPPER(?)
                  AND UPPER(purchase_channel) = UPPER(?)
                  AND effective_from <= ?
                  AND (effective_until IS NULL OR effective_until >= ?)
                ORDER BY effective_from DESC
                LIMIT 1
                """,
                (region.strip(), purchase_channel.strip(), purchase_date, purchase_date),
            ).fetchone()
            if not row:
                return None

            version = row["version"]
            allowed_days = RETURN_WINDOW_BY_VERSION.get(version, 7)
            return PolicyVersionInfo(
                policy_id=row["policy_id"],
                version=version,
                effective_from=row["effective_from"],
                effective_until=row["effective_until"],
                region=row["region"],
                purchase_channel=row["purchase_channel"],
                is_active=bool(row["is_active"]),
                allowed_return_days=allowed_days,
            )

    def save_review_record(self, payload: ReviewRecordCreate) -> ReviewRecordInfo:
        """Persist human approval or override record and update request status."""
        if payload.review_status == "overridden" and not (payload.override_reason or "").strip():
            raise ValueError("Override reason is mandatory when overriding the AI recommendation.")

        review_id = f"REV-{uuid.uuid4().hex[:10].upper()}"
        reviewed_at = utc_now_iso()
        new_req_status = "approved" if payload.review_status == "approved" else "overridden"

        with db_session(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO review_records (
                    review_id, request_id, ai_recommendation, rule_reason,
                    final_reviewer_decision, reviewer_name, override_reason,
                    generated_response, edited_response, review_status, reviewed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    review_id,
                    payload.request_id,
                    payload.ai_recommendation,
                    payload.rule_reason,
                    payload.final_reviewer_decision,
                    payload.reviewer_name,
                    (payload.override_reason or "").strip() or None,
                    payload.generated_response,
                    payload.edited_response,
                    payload.review_status,
                    reviewed_at,
                ),
            )
            conn.execute(
                "UPDATE return_requests SET request_status = ? WHERE request_id = ?",
                (new_req_status, payload.request_id),
            )

            row = conn.execute(
                """
                SELECT rr.*, req.order_id
                FROM review_records rr
                JOIN return_requests req ON rr.request_id = req.request_id
                WHERE rr.review_id = ?
                """,
                (review_id,),
            ).fetchone()

        return ReviewRecordInfo(
            review_id=row["review_id"],
            request_id=row["request_id"],
            order_id=row["order_id"],
            ai_recommendation=row["ai_recommendation"],
            rule_reason=row["rule_reason"],
            final_reviewer_decision=row["final_reviewer_decision"],
            reviewer_name=row["reviewer_name"],
            override_reason=row["override_reason"],
            generated_response=row["generated_response"],
            edited_response=row["edited_response"],
            review_status=row["review_status"],
            reviewed_at=row["reviewed_at"],
        )

    def list_review_history(
        self,
        decision_filter: Optional[str] = None,
        order_id_filter: Optional[str] = None,
    ) -> list[ReviewRecordInfo]:
        """List saved review records with optional decision and order_id filtering."""
        query = """
            SELECT rr.*, req.order_id
            FROM review_records rr
            JOIN return_requests req ON rr.request_id = req.request_id
            WHERE 1=1
        """
        params: list[str] = []
        if decision_filter and decision_filter != "ALL":
            query += " AND rr.final_reviewer_decision = ?"
            params.append(decision_filter)
        if order_id_filter and order_id_filter.strip():
            query += " AND UPPER(req.order_id) LIKE ?"
            params.append(f"%{order_id_filter.strip().upper()}%")
        query += " ORDER BY rr.reviewed_at DESC"

        with db_session(self.db_path) as conn:
            rows = conn.execute(query, tuple(params)).fetchall()
            return [
                ReviewRecordInfo(
                    review_id=row["review_id"],
                    request_id=row["request_id"],
                    order_id=row["order_id"],
                    ai_recommendation=row["ai_recommendation"],
                    rule_reason=row["rule_reason"],
                    final_reviewer_decision=row["final_reviewer_decision"],
                    reviewer_name=row["reviewer_name"],
                    override_reason=row["override_reason"],
                    generated_response=row["generated_response"],
                    edited_response=row["edited_response"],
                    review_status=row["review_status"],
                    reviewed_at=row["reviewed_at"],
                )
                for row in rows
            ]
