"""
Empirical Evaluation Harness for OmniContext.
Tests routing accuracy, SQL execution success, citation coverage, and latency
against a 12-query benchmark suite covering hybrid, rag, sql, and general intents.
"""

import json
import sys
import time
from pathlib import Path
import httpx

API_URL = "http://127.0.0.1:8000/api/query"

BENCHMARK_QUERIES = [
    {"id": "H1", "expected_route": "hybrid", "query": "Which employees qualify for the Tier 2 travel allowance based on November 2026 project hours?"},
    {"id": "H2", "expected_route": "hybrid", "query": "Which employees earned the overtime wellness bonus in 2026-11 according to company policy?"},
    {"id": "H3", "expected_route": "hybrid", "query": "Which pending Travel expense claims require VP sign-off?"},
    {"id": "H4", "expected_route": "hybrid", "query": "Which pending Home Office expense claims exceed the allowed annual stipend limit?"},
    {"id": "S1", "expected_route": "sql", "query": "List all employees in AI Engineering along with their base salary and role level."},
    {"id": "S2", "expected_route": "sql", "query": "What is the total number of project hours and overtime hours logged per department in 2026-11?"},
    {"id": "S3", "expected_route": "sql", "query": "Who has the highest base salary in the company and what is their department?"},
    {"id": "S4", "expected_route": "sql", "query": "Show the total amount of pending expense claims grouped by category."},
    {"id": "R1", "expected_route": "rag", "query": "What are the three eligibility requirements for the Tier 2 travel allowance?"},
    {"id": "R2", "expected_route": "rag", "query": "What does the internal GDPR guideline require regarding read-only analytics and explainability?"},
    {"id": "R3", "expected_route": "rag", "query": "What is the Home Office stipend cap for Remote vs Hybrid vs Onsite employees?"},
    {"id": "G1", "expected_route": "general", "query": "Hello, what tasks can you help me with inside this workspace?"},
]


def run_benchmark() -> None:
    results = []
    route_hits = 0
    sql_expected = 0
    sql_succeeded = 0
    rag_expected = 0
    rag_cited = 0

    print("Running OmniContext Empirical Evaluation Suite (12 queries)...\n")
    with httpx.Client(timeout=90.0) as client:
        for item in BENCHMARK_QUERIES:
            t0 = time.perf_counter()
            try:
                resp = client.post(API_URL, json={"query": item["query"]})
                resp.raise_for_status()
                data = resp.json()
                latency_ms = round((time.perf_counter() - t0) * 1000, 1)

                route_ok = data.get("route") == item["expected_route"]
                if route_ok:
                    route_hits += 1

                needs_sql = item["expected_route"] in {"hybrid", "sql"}
                if needs_sql:
                    sql_expected += 1
                    if data.get("sql_query") and not data.get("sql_error"):
                        sql_succeeded += 1

                needs_rag = item["expected_route"] in {"hybrid", "rag"}
                if needs_rag:
                    rag_expected += 1
                    if len(data.get("citations", [])) > 0:
                        rag_cited += 1

                record = {
                    "id": item["id"],
                    "expected_route": item["expected_route"],
                    "actual_route": data.get("route"),
                    "route_match": route_ok,
                    "sql_valid": bool(data.get("sql_query") and not data.get("sql_error")) if needs_sql else None,
                    "citations_count": len(data.get("citations", [])),
                    "latency_ms": latency_ms,
                }
                results.append(record)
                print(
                    f"[{item['id']}] expected={item['expected_route']:<7} actual={str(data.get('route')):<7} "
                    f"match={str(route_ok):<5} citations={record['citations_count']} latency={latency_ms}ms"
                )
            except Exception as exc:
                print(f"[{item['id']}] FAILED: {exc}")
                sys.exit(1)

    avg_latency = round(sum(r["latency_ms"] for r in results) / len(results), 1)
    summary = {
        "total_queries": len(results),
        "routing_accuracy_pct": round(100.0 * route_hits / len(results), 2),
        "sql_execution_success_pct": round(100.0 * sql_succeeded / max(sql_expected, 1), 2),
        "rag_citation_coverage_pct": round(100.0 * rag_cited / max(rag_expected, 1), 2),
        "avg_latency_ms": avg_latency,
        "details": results,
    }

    out_file = Path("outputs/evaluation_results.json")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n--- Markdown Summary (Ready for README.md) ---")
    print("| Metric | Result |")
    print("| :--- | :--- |")
    print(f"| Total Evaluated Queries | {summary['total_queries']} |")
    print(f"| Orchestrator Routing Accuracy | {summary['routing_accuracy_pct']}% |")
    print(f"| Read-Only SQL Execution Success | {summary['sql_execution_success_pct']}% |")
    print(f"| RAG Citation Coverage | {summary['rag_citation_coverage_pct']}% |")
    print(f"| Mean End-to-End Latency | {summary['avg_latency_ms']} ms |")
    print(f"\nSaved full results to {out_file.resolve()}")


if __name__ == "__main__":
    run_benchmark()
