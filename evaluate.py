"""Evaluation runner separating deterministic rule metrics from Groq LLM consistency metrics."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.config.settings import get_settings
from app.database.seed_data import seed_database
from app.retrieval.vector_store import build_and_persist_faiss_index
from app.services.order_service import OrderService
from app.services.policy_service import PolicyService
from app.services.response_service import ResponseService, validate_llm_response
from app.services.rule_engine import evaluate_return


def run_evaluation(skip_llm: bool = False, llm_limit: int = 8) -> dict:
    settings = get_settings()
    settings.ensure_directories()
    seed_database(db_path=settings.database_path, reset=True)
    build_and_persist_faiss_index(
        policies_dir=settings.policies_dir,
        index_path=settings.faiss_index_path,
        embedding_model_name=settings.embedding_model,
    )

    cases_path = Path(__file__).resolve().parent / "evaluation" / "labeled_cases.json"
    cases = json.loads(cases_path.read_text(encoding="utf-8"))

    order_service = OrderService(db_path=settings.database_path)
    policy_service = PolicyService(
        db_path=settings.database_path,
        policies_dir=settings.policies_dir,
        index_path=settings.faiss_index_path,
    )
    response_service = ResponseService(
        api_key=settings.groq_api_key,
        model=settings.groq_model,
        backup_model=settings.groq_backup_model,
    )

    total_order_cases = 0
    rule_correct = 0
    policy_correct = 0
    manual_expected = 0
    manual_correct = 0
    invalid_order_handled = 0
    invalid_order_total = 0

    llm_evaluated = 0
    llm_consistent = 0

    detailed_rows = []
    for case in cases:
        order_id = case["order_id"]
        order = order_service.get_order(order_id)

        if not case["order_exists"]:
            invalid_order_total += 1
            if order is None:
                invalid_order_handled += 1
            detailed_rows.append(
                {
                    "case_id": case["case_id"],
                    "order_id": order_id,
                    "status": "PASS" if order is None else "FAIL",
                    "detail": "Invalid order returned None",
                }
            )
            continue

        assert order is not None, f"Missing seeded order {order_id}"
        req = order_service.get_latest_return_request(order_id)
        assert req is not None, f"Missing seeded return request for {order_id}"

        policy, clauses = policy_service.get_policy_and_clauses(order, req.customer_message, top_k=4)
        result = evaluate_return(order, policy, req, retrieved_clauses=clauses)

        total_order_cases += 1
        actual_policy_ver = policy.version if policy else None
        policy_ok = actual_policy_ver == case["expected_policy_version"]
        rule_ok = result.decision == case["expected_decision"]

        if policy_ok:
            policy_correct += 1
        if rule_ok:
            rule_correct += 1
        if case["expected_decision"] == "MANUAL_REVIEW":
            manual_expected += 1
            if result.decision == "MANUAL_REVIEW":
                manual_correct += 1

        llm_note = "skipped"
        if not skip_llm and settings.groq_api_key and llm_evaluated < llm_limit:
            llm_evaluated += 1
            llm_out = response_service.generate_response(
                order=order,
                policy=policy,
                clauses=clauses,
                request=req,
                rule_result=result,
                allow_offline_fallback=False,
            )
            allowed_ids = [c.clause_id for c in clauses]
            valid, errs = validate_llm_response(
                {
                    "decision": llm_out.decision,
                    "explanation": llm_out.explanation,
                    "customer_reply": llm_out.customer_reply,
                    "policy_references": llm_out.policy_references,
                },
                result,
                allowed_ids,
            )
            if valid and not llm_out.is_offline_template:
                llm_consistent += 1
                llm_note = "consistent"
            else:
                llm_note = f"failed: {errs}"

        detailed_rows.append(
            {
                "case_id": case["case_id"],
                "order_id": order_id,
                "expected_policy": case["expected_policy_version"],
                "actual_policy": actual_policy_ver,
                "expected_decision": case["expected_decision"],
                "actual_decision": result.decision,
                "rule_ok": rule_ok,
                "policy_ok": policy_ok,
                "llm": llm_note,
            }
        )

    summary = {
        "total_cases": len(cases),
        "evaluated_orders": total_order_cases,
        "rule_engine_decision_accuracy": round(rule_correct / total_order_cases, 4) if total_order_cases else 0.0,
        "policy_version_selection_accuracy": round(policy_correct / total_order_cases, 4) if total_order_cases else 0.0,
        "manual_review_routing_accuracy": round(manual_correct / manual_expected, 4) if manual_expected else 0.0,
        "invalid_order_lookup_accuracy": round(invalid_order_handled / invalid_order_total, 4) if invalid_order_total else 1.0,
        "llm_cases_evaluated": llm_evaluated,
        "llm_response_consistency_rate": (
            round(llm_consistent / llm_evaluated, 4) if llm_evaluated else None
        ),
        "details": detailed_rows,
    }
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Returns & Refund Review Tool.")
    parser.add_argument("--skip-llm", action="store_true", help="Skip live Groq LLM calls.")
    parser.add_argument("--llm-limit", type=int, default=8, help="Max cases to evaluate via live Groq API.")
    args = parser.parse_args()

    report = run_evaluation(skip_llm=args.skip_llm, llm_limit=args.llm_limit)
    print("=" * 64)
    print("RETURNS & REFUND REVIEW TOOL — EVALUATION SUMMARY")
    print("=" * 64)
    print(f"Total Labeled Cases:              {report['total_cases']}")
    print(f"Rule-Engine Decision Accuracy:    {report['rule_engine_decision_accuracy'] * 100:.1f}%")
    print(f"Policy-Version Selection Acc.:    {report['policy_version_selection_accuracy'] * 100:.1f}%")
    print(f"Manual-Review Routing Accuracy:   {report['manual_review_routing_accuracy'] * 100:.1f}%")
    print(f"Invalid Order Lookup Accuracy:    {report['invalid_order_lookup_accuracy'] * 100:.1f}%")
    if report["llm_response_consistency_rate"] is not None:
        print(
            f"Groq LLM Response Consistency:    {report['llm_response_consistency_rate'] * 100:.1f}% "
            f"({report['llm_cases_evaluated']} live cases)"
        )
    else:
        print("Groq LLM Response Consistency:    SKIPPED")
    print("=" * 64)
    for row in report["details"]:
        print(row)


if __name__ == "__main__":
    main()
