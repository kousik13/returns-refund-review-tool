"""Flask REST API and HTML dashboard integration tests."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from app.config.settings import get_settings
from app.database.seed_data import seed_database
from app.retrieval.vector_store import build_and_persist_faiss_index
from app.services.response_service import ResponseService
from app.ui.flask_app import create_app


class _StubClient:
    def __init__(self, decision_for_reply: str = "ELIGIBLE"):
        outer = self
        self.decision_for_reply = decision_for_reply

        class _Completions:
            def create(self, **kwargs):
                user_msg = kwargs["messages"][1]["content"]
                decision = "ELIGIBLE"
                for cand in ("NOT_ELIGIBLE", "MANUAL_REVIEW", "ELIGIBLE"):
                    if f"Decision: {cand}" in user_msg:
                        decision = cand
                        break
                reply_map = {
                    "ELIGIBLE": "Hello, your return meets our policy criteria for review approval.",
                    "NOT_ELIGIBLE": "Hello, unfortunately this order does not qualify for return under our policy.",
                    "MANUAL_REVIEW": "Hello, your return request requires manual specialist review. Please provide any missing details.",
                }
                payload = json.dumps(
                    {
                        "decision": decision,
                        "explanation": f"Aligned with rule decision {decision}.",
                        "customer_reply": reply_map[decision],
                        "policy_references": ["POLICY-V3-US-WEB-CLAUSE-01"],
                    }
                )
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content=payload))]
                )

        self.chat = SimpleNamespace(completions=_Completions())


def _build_test_client(tmp_path: Path):
    db_file = tmp_path / "orders.db"
    seed_database(db_path=db_file, reset=True)
    settings = get_settings()
    idx_dir = tmp_path / "faiss_index"
    build_and_persist_faiss_index(
        policies_dir=settings.policies_dir,
        index_path=idx_dir,
        embedding_model_name=settings.embedding_model,
    )
    stub_llm = ResponseService(api_key="test-key", client=_StubClient())
    flask_app = create_app(
        db_path=db_file,
        policies_dir=settings.policies_dir,
        index_path=idx_dir,
        response_service=stub_llm,
    )
    flask_app.config["TESTING"] = True
    return flask_app.test_client()


def test_flask_pages_and_order_lookup(tmp_path: Path) -> None:
    client = _build_test_client(tmp_path)

    res_home = client.get("/")
    assert res_home.status_code == 200
    assert b"Returns &amp; Refund Review Console" in res_home.data

    res_health = client.get("/api/health")
    assert res_health.status_code == 200
    assert res_health.get_json()["clause_count"] == 45

    res_ok = client.get("/api/orders/ORD-1001")
    assert res_ok.status_code == 200
    assert res_ok.get_json()["order"]["order_id"] == "ORD-1001"

    res_bad = client.get("/api/orders/ORD-9999")
    assert res_bad.status_code == 404


def test_flask_evaluate_regenerate_and_review_override_flow(tmp_path: Path) -> None:
    client = _build_test_client(tmp_path)

    eval_res = client.post(
        "/api/evaluate",
        json={
            "order_id": "ORD-1001",
            "customer_message": "Headphones did not fit comfortably.",
            "request_date": "2026-12-20",
            "product_condition": "unopened",
            "purchase_proof_available": True,
            "packaging_available": True,
        },
    )
    assert eval_res.status_code == 200
    body = eval_res.get_json()
    assert body["rule_result"]["decision"] == "ELIGIBLE"
    assert body["policy"]["version"] == "3.0"
    assert body["llm_output"]["decision"] == "ELIGIBLE"

    regen_res = client.post(
        "/api/regenerate",
        json={
            "order_id": "ORD-1001",
            "customer_message": "Headphones did not fit comfortably.",
            "request_date": "2026-12-20",
            "product_condition": "unopened",
            "purchase_proof_available": True,
            "packaging_available": True,
            "request_id": body["request"]["request_id"],
        },
    )
    assert regen_res.status_code == 200
    assert regen_res.get_json()["rule_result"]["decision"] == "ELIGIBLE"

    # Override without reason must fail with 400
    bad_save = client.post(
        "/api/reviews",
        json={
            "request_id": body["request"]["request_id"],
            "ai_recommendation": "ELIGIBLE",
            "rule_reason": body["rule_result"]["reason"],
            "final_reviewer_decision": "NOT_ELIGIBLE",
            "reviewer_name": "Rep 01",
            "override_reason": "",
            "generated_response": body["llm_output"]["customer_reply"],
            "edited_response": body["llm_output"]["customer_reply"],
        },
    )
    assert bad_save.status_code == 400

    # Valid save
    good_save = client.post(
        "/api/reviews",
        json={
            "request_id": body["request"]["request_id"],
            "ai_recommendation": "ELIGIBLE",
            "rule_reason": body["rule_result"]["reason"],
            "final_reviewer_decision": "NOT_ELIGIBLE",
            "reviewer_name": "Rep 01",
            "override_reason": "Serial mismatch reported in warehouse note.",
            "generated_response": body["llm_output"]["customer_reply"],
            "edited_response": "Updated customer reply.",
        },
    )
    assert good_save.status_code == 201

    hist = client.get("/api/reviews?decision=NOT_ELIGIBLE&order_id=ORD-1001")
    assert hist.status_code == 200
    reviews = hist.get_json()["reviews"]
    assert len(reviews) == 1
    assert reviews[0]["review_status"] == "overridden"
