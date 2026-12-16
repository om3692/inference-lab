import asyncio
import json
import operator
import re
import time
from typing import Annotated, Any, Dict, List, TypedDict
from langgraph.graph import END, START, StateGraph
from backend.config import settings
from backend.llm_client import invoke_llm
from backend.rag_engine import rag_engine
from backend.sql_engine import sql_engine


class AgentState(TypedDict):
    query: str
    route: str
    route_rationale: str
    rag_context: str
    rag_citations: List[Dict[str, Any]]
    sql_query: str
    sql_columns: List[str]
    sql_rows: List[List[Any]]
    sql_error: str
    sql_retries: int
    final_answer: str
    reasoning_trace: Annotated[List[Dict[str, Any]], operator.add]


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    match = re.search(r"\{.*\}", raw_text, re.DOTALL)
    if not match:
        return {}
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}


async def router_node(state: AgentState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    schema = await asyncio.to_thread(sql_engine.get_schema_summary)
    pdfs = await asyncio.to_thread(rag_engine.list_pdfs)

    system_prompt = (
        "You are an expert query router for an Enterprise Hybrid RAG & SQL Workspace.\n"
        "Classify the user's question into exactly ONE route:\n"
        "- 'hybrid': Requires BOTH policy/rule documents (PDFs) AND numerical/employee records (SQL).\n"
        "- 'rag': Requires ONLY policy documents, guidelines, or textual rules.\n"
        "- 'sql': Requires ONLY structured database queries (counts, sums, lists, salaries, hours).\n"
        "- 'general': Greeting or general question needing neither database nor policies.\n\n"
        'Return ONLY valid JSON: {"route": "hybrid|rag|sql|general", "rationale": "one concise sentence"}'
    )
    user_prompt = (
        f"Available PDFs: {pdfs}\n"
        f"Available SQL Schema:\n{schema}\n\n"
        f"User Query: {state['query']}"
    )

    raw = await asyncio.to_thread(invoke_llm, system_prompt, user_prompt, True, 0.0)
    parsed = _extract_json_object(raw)
    route = str(parsed.get("route", "hybrid")).lower()
    if route not in {"hybrid", "rag", "sql", "general"}:
        route = "hybrid"
    rationale = str(parsed.get("rationale", "Routing query across available knowledge sources."))
    duration_ms = round((time.perf_counter() - t0) * 1000, 1)

    return {
        "route": route,
        "route_rationale": rationale,
        "reasoning_trace": [
            {
                "step": "router",
                "status": "completed",
                "title": f"Orchestrator Routed to {route.upper()}",
                "detail": rationale,
                "duration_ms": duration_ms,
                "payload": {"route": route},
            }
        ],
    }


async def rag_node(state: AgentState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    context, citations = await asyncio.to_thread(rag_engine.retrieve, state["query"])
    duration_ms = round((time.perf_counter() - t0) * 1000, 1)

    status = "completed" if citations else "warning"
    detail = (
        f"Retrieved {len(citations)} policy passage(s) from ChromaDB via local BGE embeddings."
        if citations
        else "No matching policy passages found (workspace PDF folder may be empty)."
    )

    return {
        "rag_context": context,
        "rag_citations": citations,
        "reasoning_trace": [
            {
                "step": "rag",
                "status": status,
                "title": "Unstructured Policy Retrieval (ChromaDB)",
                "detail": detail,
                "duration_ms": duration_ms,
                "payload": {"citations": citations},
            }
        ],
    }


async def sql_gen_node(state: AgentState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    tables = await asyncio.to_thread(sql_engine.list_tables)
    if not tables:
        duration_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {
            "sql_query": "",
            "sql_error": "SQLite database is empty or missing. Seed the database to enable SQL analytics.",
            "sql_retries": settings.max_sql_retries,
            "reasoning_trace": [
                {
                    "step": "sql_gen",
                    "status": "warning",
                    "title": "Structured Database Unavailable",
                    "detail": "No SQLite tables detected in data/omnicontext.db.",
                    "duration_ms": duration_ms,
                    "payload": None,
                }
            ],
        }

    schema = await asyncio.to_thread(sql_engine.get_schema_summary)
    policy_hint = state.get("rag_context", "")

    system_prompt = (
        "You are an elite SQLite Text-to-SQL engineer.\n"
        "Write a single, valid, read-only SQLite SELECT query to answer the user's question.\n"
        "Rules:\n"
        "1. Use ONLY tables and columns present in the provided schema.\n"
        "2. If policy rules are provided below, translate every threshold, tenure, department, "
        "or role_level condition faithfully into SQL WHERE clauses.\n"
        "3. Never use INSERT, UPDATE, DELETE, DROP, or multiple statements.\n"
        "4. Return ONLY the raw SQL query with no markdown explanation."
    )
    user_prompt = (
        f"SQLite Schema:\n{schema}\n\n"
        f"Relevant Policy Context (if any):\n{policy_hint or 'None'}\n\n"
        f"User Question: {state['query']}"
    )

    raw_sql = await asyncio.to_thread(invoke_llm, system_prompt, user_prompt, False, 0.0)
    clean_sql, _ = sql_engine.sanitize_sql(raw_sql)
    candidate_sql = clean_sql or raw_sql
    duration_ms = round((time.perf_counter() - t0) * 1000, 1)

    return {
        "sql_query": candidate_sql,
        "sql_retries": 0,
        "reasoning_trace": [
            {
                "step": "sql_gen",
                "status": "completed",
                "title": "Text-to-SQL Synthesis",
                "detail": "Generated read-only SQLite query grounded in live schema and retrieved policy rules.",
                "duration_ms": duration_ms,
                "payload": {"sql": candidate_sql},
            }
        ],
    }


async def sql_exec_node(state: AgentState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    if not state.get("sql_query"):
        return {}

    clean_sql, columns, rows, error = await asyncio.to_thread(
        sql_engine.execute_readonly, state["sql_query"]
    )
    duration_ms = round((time.perf_counter() - t0) * 1000, 1)

    if error:
        return {
            "sql_query": clean_sql,
            "sql_columns": [],
            "sql_rows": [],
            "sql_error": error,
            "reasoning_trace": [
                {
                    "step": "sql_exec",
                    "status": "warning",
                    "title": f"SQL Execution Guard Triggered (Attempt {state.get('sql_retries', 0) + 1})",
                    "detail": error,
                    "duration_ms": duration_ms,
                    "payload": {"sql": clean_sql, "error": error},
                }
            ],
        }

    return {
        "sql_query": clean_sql,
        "sql_columns": columns,
        "sql_rows": rows,
        "sql_error": "",
        "reasoning_trace": [
            {
                "step": "sql_exec",
                "status": "completed",
                "title": "Read-Only SQL Executed Safely",
                "detail": f"Returned {len(rows)} row(s) across {len(columns)} column(s).",
                "duration_ms": duration_ms,
                "payload": {"sql": clean_sql, "row_count": len(rows)},
            }
        ],
    }


async def sql_fix_node(state: AgentState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    schema = await asyncio.to_thread(sql_engine.get_schema_summary)
    next_retry = state.get("sql_retries", 0) + 1

    system_prompt = (
        "You are a SQLite debugger. Fix the broken SQL query based on the exact SQLite error message "
        "and schema. Return ONLY the corrected read-only SELECT query."
    )
    user_prompt = (
        f"Schema:\n{schema}\n\n"
        f"Original Question: {state['query']}\n"
        f"Broken SQL:\n{state['sql_query']}\n\n"
        f"Error Message:\n{state['sql_error']}"
    )

    fixed_raw = await asyncio.to_thread(invoke_llm, system_prompt, user_prompt, False, 0.0)
    clean_sql, _ = sql_engine.sanitize_sql(fixed_raw)
    candidate_sql = clean_sql or fixed_raw
    duration_ms = round((time.perf_counter() - t0) * 1000, 1)

    return {
        "sql_query": candidate_sql,
        "sql_retries": next_retry,
        "reasoning_trace": [
            {
                "step": "sql_fix",
                "status": "running",
                "title": f"Autonomous SQL Self-Correction (Retry {next_retry}/{settings.max_sql_retries})",
                "detail": "Diagnosed execution error and rewrote read-only SQL query.",
                "duration_ms": duration_ms,
                "payload": {"fixed_sql": candidate_sql},
            }
        ],
    }


async def synthesizer_node(state: AgentState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    system_prompt = (
        "You are OmniContext, an executive-grade AI analyst.\n"
        "Synthesize a clear, authoritative, well-formatted Markdown answer using ONLY the verified "
        "Policy Context and SQL Execution Results below.\n"
        "- Explicitly cite policy document names and sections when referencing rules.\n"
        "- Present structured records cleanly using concise bullet points or Markdown tables.\n"
        "- If SQL returned 0 rows or an error persisted, explain transparently without inventing numbers."
    )

    sql_summary = "Not applicable."
    if state.get("sql_query") or state.get("sql_error"):
        if state.get("sql_error"):
            sql_summary = f"SQL Unavailable/Failed: {state['sql_error']}\nQuery: {state.get('sql_query', '')}"
        else:
            sql_summary = (
                f"Executed SQL:\n{state['sql_query']}\n"
                f"Columns: {state.get('sql_columns', [])}\n"
                f"Rows: {state.get('sql_rows', [])}"
            )

    user_prompt = (
        f"User Question: {state['query']}\n"
        f"Route Taken: {state.get('route')}\n\n"
        f"--- POLICY CONTEXT (RAG) ---\n{state.get('rag_context') or 'Not queried.'}\n\n"
        f"--- STRUCTURED DATA (SQL) ---\n{sql_summary}"
    )

    answer = await asyncio.to_thread(invoke_llm, system_prompt, user_prompt, False, 0.1)
    duration_ms = round((time.perf_counter() - t0) * 1000, 1)

    return {
        "final_answer": answer,
        "reasoning_trace": [
            {
                "step": "synthesizer",
                "status": "completed",
                "title": "Executive Response Synthesized",
                "detail": "Merged verified policy citations and database evidence into final response.",
                "duration_ms": duration_ms,
                "payload": None,
            }
        ],
    }


def route_after_router(state: AgentState) -> str:
    route = state.get("route", "hybrid")
    if route in {"rag", "hybrid"}:
        return "rag_node"
    if route == "sql":
        return "sql_gen_node"
    return "synthesizer_node"


def route_after_rag(state: AgentState) -> str:
    if state.get("route") == "hybrid":
        return "sql_gen_node"
    return "synthesizer_node"


def route_after_sql_exec(state: AgentState) -> str:
    has_error = bool(state.get("sql_error"))
    retries = state.get("sql_retries", 0)
    if has_error and retries < settings.max_sql_retries:
        return "sql_fix_node"
    return "synthesizer_node"


def build_agent_graph():
    builder = StateGraph(AgentState)

    builder.add_node("router_node", router_node)
    builder.add_node("rag_node", rag_node)
    builder.add_node("sql_gen_node", sql_gen_node)
    builder.add_node("sql_exec_node", sql_exec_node)
    builder.add_node("sql_fix_node", sql_fix_node)
    builder.add_node("synthesizer_node", synthesizer_node)

    builder.add_edge(START, "router_node")
    builder.add_conditional_edges(
        "router_node",
        route_after_router,
        {
            "rag_node": "rag_node",
            "sql_gen_node": "sql_gen_node",
            "synthesizer_node": "synthesizer_node",
        },
    )
    builder.add_conditional_edges(
        "rag_node",
        route_after_rag,
        {
            "sql_gen_node": "sql_gen_node",
            "synthesizer_node": "synthesizer_node",
        },
    )
    builder.add_edge("sql_gen_node", "sql_exec_node")
    builder.add_conditional_edges(
        "sql_exec_node",
        route_after_sql_exec,
        {
            "sql_fix_node": "sql_fix_node",
            "synthesizer_node": "synthesizer_node",
        },
    )
    builder.add_edge("sql_fix_node", "sql_exec_node")
    builder.add_edge("synthesizer_node", END)

    return builder.compile()


agent_graph = build_agent_graph()


def make_initial_state(query: str) -> AgentState:
    return {
        "query": query,
        "route": "",
        "route_rationale": "",
        "rag_context": "",
        "rag_citations": [],
        "sql_query": "",
        "sql_columns": [],
        "sql_rows": [],
        "sql_error": "",
        "sql_retries": 0,
        "final_answer": "",
        "reasoning_trace": [],
    }
