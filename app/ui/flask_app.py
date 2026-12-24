"""Flask application factory and REST API for the Returns & Refund Review Console."""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, render_template, request

from app.config.settings import get_settings
from app.database.models import ReturnRequestInfo
from app.database.seed_data import seed_database
from app.retrieval.vector_store import load_or_build_faiss_index
from app.services.order_service import OrderService
from app.services.policy_service import PolicyService
from app.services.response_service import ResponseService
from app.services.review_service import ReviewService
from app.services.rule_engine import evaluate_return


def _current_request_date(tz_name: str) -> str:
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("UTC")
    return datetime.now(tz).date().isoformat()


def create_app(
    db_path: Path | str | None = None,
    policies_dir: Path | str | None = None,
    index_path: Path | str | None = None,
    response_service: ResponseService | None = None,
) -> Flask:
    """Create and configure the Flask web application."""
    ui_dir = Path(__file__).resolve().parent
    flask_app = Flask(
        __name__,
        template_folder=str(ui_dir / "templates"),
        static_folder=str(ui_dir / "static"),
    )

    settings = get_settings()
    settings.ensure_directories()

    resolved_db = Path(db_path) if db_path is not None else settings.database_path
    resolved_policies = Path(policies_dir) if policies_dir is not None else settings.policies_dir
    resolved_index = Path(index_path) if index_path is not None else settings.faiss_index_path

    if not resolved_db.exists():
        seed_database(db_path=resolved_db, reset=False)

    vectorstore = load_or_build_faiss_index(
        policies_dir=resolved_policies,
        index_path=resolved_index,
        embedding_model_name=settings.embedding_model,
    )
    clause_count = int(getattr(vectorstore.index, "ntotal", 0) or 0)

    order_service = OrderService(db_path=resolved_db)
    policy_service = PolicyService(
        db_path=resolved_db,
        policies_dir=resolved_policies,
        index_path=resolved_index,
    )
    policy_service._retriever = None
    from app.retrieval.policy_retriever import PolicyRetriever

    policy_service._retriever = PolicyRetriever(
        vectorstore=vectorstore,
        policies_dir=resolved_policies,
        index_path=resolved_index,
    )
    llm_service = response_service or ResponseService(
        api_key=settings.groq_api_key,
        model=settings.groq_model,
        backup_model=settings.groq_backup_model,
    )
    review_service = ReviewService(db_path=resolved_db)

    def _status_payload() -> dict:
        groq_configured = bool(
            settings.groq_api_key and not settings.groq_api_key.startswith("your_")
        )
        return {
            "status": "healthy",
            "db_ready": resolved_db.exists(),
            "faiss_ready": clause_count > 0,
            "clause_count": clause_count,
            "groq_configured": groq_configured,
            "groq_model": settings.groq_model,
            "app_timezone": settings.app_timezone,
            "clock_date": _current_request_date(settings.app_timezone),
        }

    @flask_app.route("/")
    def index():
        return render_template("index.html", status=_status_payload())

    @flask_app.route("/api/health", methods=["GET"])
    def health():
        return jsonify(_status_payload()), 200

    @flask_app.route("/api/orders", methods=["GET"])
    def list_orders():
        orders = order_service.list_orders()
        return jsonify({"orders": orders}), 200

    @flask_app.route("/api/orders/<order_id>", methods=["GET"])
    def get_order_endpoint(order_id: str):
        order = order_service.get_order(order_id)
        if order is None:
            return jsonify({"error": f"Order '{order_id}' was not found in SQLite."}), 404
        seeded_req = order_service.get_latest_return_request(order.order_id)
        order_dict = order.model_dump()
        order_dict["total_amount"] = order.total_amount
        order_dict["all_items_returnable"] = order.all_items_returnable
        return jsonify(
            {
                "order": order_dict,
                "seeded_request": seeded_req.model_dump() if seeded_req else None,
                "clock_date": _current_request_date(settings.app_timezone),
            }
        ), 200

    def _run_evaluation_pipeline(payload: dict, create_req: bool = True) -> tuple[dict, int]:
        order_id = str(payload.get("order_id", "")).strip()
        customer_message = str(payload.get("customer_message", "")).strip()
        if not order_id:
            return {"error": "Order ID is required."}, 400
        if not customer_message:
            return {"error": "Customer message is required."}, 400

        order = order_service.get_order(order_id)
        if order is None:
            return {"error": f"Order '{order_id}' was not found in SQLite."}, 404

        req_date = str(payload.get("request_date") or "").strip() or _current_request_date(
            settings.app_timezone
        )
        raw_cond = payload.get("product_condition")
        product_condition = (
            None
            if raw_cond is None or str(raw_cond).strip().lower() in {"", "missing", "none"}
            else str(raw_cond).strip().lower()
        )
        proof_avail = payload.get("purchase_proof_available")
        pkg_avail = payload.get("packaging_available")
        req_id = str(payload.get("request_id") or "").strip() or f"REQ-{uuid.uuid4().hex[:8].upper()}"

        req_info = ReturnRequestInfo(
            request_id=req_id,
            order_id=order.order_id,
            customer_message=customer_message,
            request_date=req_date,
            product_condition=product_condition,
            purchase_proof_available=None if proof_avail is None else bool(proof_avail),
            packaging_available=None if pkg_avail is None else bool(pkg_avail),
            request_status="pending_review",
        )
        if create_req:
            order_service.create_return_request(req_info)

        policy, clauses = policy_service.get_policy_and_clauses(
            order=order,
            customer_message=req_info.customer_message,
            top_k=4,
        )
        rule_result = evaluate_return(
            order=order,
            policy=policy,
            request=req_info,
            retrieved_clauses=clauses,
        )
        llm_output = llm_service.generate_response(
            order=order,
            policy=policy,
            clauses=clauses,
            request=req_info,
            rule_result=rule_result,
            allow_offline_fallback=True,
        )

        order_dict = order.model_dump()
        order_dict["total_amount"] = order.total_amount
        order_dict["all_items_returnable"] = order.all_items_returnable

        return {
            "order": order_dict,
            "request": req_info.model_dump(),
            "policy": policy.model_dump() if policy else None,
            "clauses": [c.model_dump() for c in clauses],
            "rule_result": rule_result.model_dump(),
            "llm_output": llm_output.model_dump(),
        }, 200

    @flask_app.route("/api/evaluate", methods=["POST"])
    def evaluate_endpoint():
        payload = request.get_json(silent=True) or {}
        body, status_code = _run_evaluation_pipeline(payload, create_req=True)
        return jsonify(body), status_code

    @flask_app.route("/api/regenerate", methods=["POST"])
    def regenerate_endpoint():
        payload = request.get_json(silent=True) or {}
        body, status_code = _run_evaluation_pipeline(payload, create_req=False)
        return jsonify(body), status_code

    @flask_app.route("/api/reviews", methods=["POST"])
    def save_review_endpoint():
        payload = request.get_json(silent=True) or {}
        try:
            saved = review_service.submit_review(
                request_id=str(payload.get("request_id", "")).strip(),
                ai_recommendation=payload.get("ai_recommendation"),
                rule_reason=str(payload.get("rule_reason", "")),
                final_reviewer_decision=payload.get("final_reviewer_decision"),
                reviewer_name=str(payload.get("reviewer_name", "")),
                override_reason=payload.get("override_reason"),
                generated_response=str(payload.get("generated_response", "")),
                edited_response=str(payload.get("edited_response", "")),
            )
            return jsonify({"review": saved.model_dump()}), 201
        except Exception as exc:
            return jsonify({"error": str(exc)}), 400

    @flask_app.route("/api/reviews", methods=["GET"])
    def list_reviews_endpoint():
        decision_filter = request.args.get("decision", "ALL")
        order_id_filter = request.args.get("order_id", "")
        records = review_service.get_history(
            decision_filter=decision_filter,
            order_id_filter=order_id_filter,
        )
        return jsonify({"reviews": [r.model_dump() for r in records]}), 200

    return flask_app
