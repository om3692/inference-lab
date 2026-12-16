import html
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
import httpx
import pandas as pd
import streamlit as st
from websocket import create_connection

BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
BACKEND_WS_URL = os.getenv(
    "BACKEND_WS_URL",
    BACKEND_URL.replace("https://", "wss://").replace("http://", "ws://") + "/ws/query",
)

DEMO_PROMPTS = [
    (
        "HYBRID · POLICY + SQL",
        "Which employees are eligible for the Tier 2 travel allowance based on November 2026 project hours?",
    ),
    (
        "HYBRID · COMPLIANCE AUDIT",
        "Which pending expense claims require VP sign-off or violate the Home Office stipend policy?",
    ),
    (
        "SQL · ANALYTICS",
        "Rank each department by total project hours and overtime hours logged in 2026-11.",
    ),
    (
        "RAG · GOVERNANCE",
        "What are the GDPR read-only analytics and explainability requirements in our internal guidelines?",
    ),
]

st.set_page_config(
    page_title="OmniContext | Hybrid RAG & SQL Workspace",
    page_icon="◆",
    layout="wide",
    initial_sidebar_state="expanded",
)


def inject_css() -> None:
    css_path = Path(__file__).parent / "styles.css"
    if css_path.exists():
        st.markdown(f"<style>{css_path.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def fetch_health() -> Optional[Dict[str, Any]]:
    try:
        with httpx.Client(timeout=4.0) as client:
            r = client.get(f"{BACKEND_URL}/api/health")
            r.raise_for_status()
            return r.json()
    except Exception:
        return None


def fetch_schema() -> Optional[Dict[str, Any]]:
    try:
        with httpx.Client(timeout=4.0) as client:
            r = client.get(f"{BACKEND_URL}/api/schema")
            r.raise_for_status()
            return r.json()
    except Exception:
        return None


def upload_pdf_to_backend(filename: str, content: bytes) -> Dict[str, Any]:
    with httpx.Client(timeout=120.0) as client:
        resp = client.post(
            f"{BACKEND_URL}/api/upload-pdf",
            files={"file": (filename, content, "application/pdf")},
        )
        resp.raise_for_status()
        return resp.json()


def delete_pdf_from_backend(filename: str) -> Dict[str, Any]:
    with httpx.Client(timeout=120.0) as client:
        resp = client.delete(f"{BACKEND_URL}/api/pdfs/{filename}")
        resp.raise_for_status()
        return resp.json()


def render_trace_html(events: List[Dict[str, Any]], loading: bool = False) -> str:
    cards: List[str] = []
    dot_map = {
        "completed": "dot-emerald",
        "running": "dot-cyan",
        "warning": "dot-amber",
        "error": "dot-rose",
    }
    for ev in events:
        status = ev.get("status", "completed")
        dot_cls = dot_map.get(status, "dot-emerald")
        title = html.escape(str(ev.get("title", "Agent Step")))
        detail = html.escape(str(ev.get("detail", "")))
        dur = float(ev.get("duration_ms", 0.0) or 0.0)
        latency_html = f'<span class="trace-latency">{dur:.0f} ms</span>' if dur > 0 else ""
        cards.append(
            f'<div class="trace-card {html.escape(status)}">'
            f'  <div>'
            f'    <div class="trace-title"><span class="dot {dot_cls}"></span>{title}</div>'
            f'    <div class="trace-detail">{detail}</div>'
            f'  </div>'
            f'  {latency_html}'
            f'</div>'
        )
    if loading:
        cards.append('<div class="skeleton-box"></div>')
    return f'<div class="trace-container">{"".join(cards)}</div>'


def render_evidence_tabs(record: Dict[str, Any]) -> None:
    trace = record.get("reasoning_trace") or []
    sql_query = record.get("sql_query")
    sql_cols = record.get("sql_columns") or []
    sql_rows = record.get("sql_rows") or []
    sql_error = record.get("sql_error")
    citations = record.get("citations") or []

    tab_trace, tab_sql, tab_rag = st.tabs(
        [
            f"Reasoning Trace ({len(trace)})",
            f"SQL & Data ({len(sql_rows)} rows)" if sql_query else "SQL & Data",
            f"Policy Citations ({len(citations)})",
        ]
    )

    with tab_trace:
        if trace:
            st.markdown(render_trace_html(trace, loading=False), unsafe_allow_html=True)
        else:
            st.caption("No reasoning trace recorded for this response.")

    with tab_sql:
        if sql_query:
            st.code(sql_query, language="sql")
            if sql_error:
                st.warning(f"Execution Notice: {sql_error}")
            elif sql_cols and sql_rows:
                df = pd.DataFrame(sql_rows, columns=sql_cols)
                st.dataframe(df, use_container_width=True, hide_index=True)
            else:
                st.info("Query executed safely and returned 0 matching rows.")
        elif sql_error:
            st.warning(sql_error)
        else:
            st.caption("Structured SQL node was not required for this query route.")

    with tab_rag:
        if citations:
            blocks = []
            for c in citations:
                src = html.escape(str(c.get("source", "Unknown")))
                page = html.escape(str(c.get("page", "1")))
                score = float(c.get("score", 0.0) or 0.0)
                snippet = html.escape(str(c.get("snippet", "")))
                blocks.append(
                    f'<div class="citation-card">'
                    f'  <div class="citation-header">'
                    f'    <span class="citation-source">{src} · Page {page}</span>'
                    f'    <span class="citation-score">{score:.3f} similarity</span>'
                    f'  </div>'
                    f'  <div class="citation-snippet">{snippet}</div>'
                    f'</div>'
                )
            st.markdown("".join(blocks), unsafe_allow_html=True)
        else:
            st.caption("Unstructured policy retrieval was not required or returned no matches.")


def stream_query_execution(query: str, trace_placeholder) -> Dict[str, Any]:
    """Streams real-time LangGraph node traces over WebSocket with automatic REST fallback."""
    live_events: List[Dict[str, Any]] = []
    trace_placeholder.markdown(render_trace_html(live_events, loading=True), unsafe_allow_html=True)

    try:
        ws = create_connection(BACKEND_WS_URL, timeout=120)
        try:
            ws.send(json.dumps({"query": query}))
            while True:
                raw_msg = ws.recv()
                msg = json.loads(raw_msg)
                mtype = msg.get("type")

                if mtype == "trace":
                    live_events.append(msg["event"])
                    trace_placeholder.markdown(
                        render_trace_html(live_events, loading=True),
                        unsafe_allow_html=True,
                    )
                elif mtype == "final":
                    trace_placeholder.empty()
                    return msg["data"]
                elif mtype == "error":
                    raise RuntimeError(msg.get("message", "Unknown agent pipeline error."))
        finally:
            ws.close()
    except RuntimeError:
        raise
    except Exception:
        with httpx.Client(timeout=120.0) as client:
            resp = client.post(f"{BACKEND_URL}/api/query", json={"query": query})
            if resp.status_code != 200:
                detail = resp.text
                try:
                    detail = resp.json().get("detail", detail)
                except Exception:
                    pass
                raise RuntimeError(detail)
            trace_placeholder.empty()
            return resp.json()


def typing_stream(text: str):
    """Yields smooth chunks for a refined, tactile typing reveal."""
    words = text.split(" ")
    chunk_size = 4
    for i in range(0, len(words), chunk_size):
        chunk = " ".join(words[i : i + chunk_size])
        yield chunk + (" " if i + chunk_size < len(words) else "")
        time.sleep(0.015)


def render_sidebar(health: Optional[Dict[str, Any]], schema: Optional[Dict[str, Any]]) -> None:
    with st.sidebar:
        st.markdown(
            '<div style="font-size:1.1rem;font-weight:700;letter-spacing:-0.02em;margin-bottom:2px;">Workspace Control</div>'
            '<div style="font-size:0.78rem;color:#98a3b8;margin-bottom:14px;">Manage policy PDFs & inspect live SQL schema</div>',
            unsafe_allow_html=True,
        )

        st.markdown('<div class="sidebar-section-label">Policy Knowledge Base (PDF)</div>', unsafe_allow_html=True)
        uploaded = st.file_uploader(
            "Drop corporate policy PDFs",
            type=["pdf"],
            label_visibility="collapsed",
            help="Uploaded PDFs are embedded locally with BAAI/bge-small-en-v1.5 into ChromaDB.",
        )
        if uploaded is not None:
            file_key = f"{uploaded.name}:{uploaded.size}"
            if st.session_state.get("last_uploaded_key") != file_key:
                with st.spinner(f"Indexing {uploaded.name} locally..."):
                    try:
                        res = upload_pdf_to_backend(uploaded.name, uploaded.getvalue())
                        st.session_state["last_uploaded_key"] = file_key
                        st.success(f"Indexed {res['filename']} ({res['total_chunks']} chunks)")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Upload failed: {exc}")

        pdfs = (health or {}).get("indexed_pdfs", [])
        if pdfs:
            for pdf_name in pdfs:
                col_a, col_b = st.columns([5, 1])
                with col_a:
                    st.markdown(
                        f'<div style="font-size:0.79rem;padding:6px 0;color:#cbd5e1;font-family:JetBrains Mono,monospace;">'
                        f'{html.escape(pdf_name)}</div>',
                        unsafe_allow_html=True,
                    )
                with col_b:
                    if st.button("×", key=f"del_{pdf_name}", help=f"Remove {pdf_name}"):
                        with st.spinner("Rebuilding vector index..."):
                            try:
                                delete_pdf_from_backend(pdf_name)
                                st.rerun()
                            except Exception as exc:
                                st.error(str(exc))
        else:
            st.caption("No PDFs loaded yet. Drag and drop a policy PDF above.")

        st.markdown('<div class="sidebar-section-label">Read-Only SQLite Schema</div>', unsafe_allow_html=True)
        tables = (schema or {}).get("tables", [])
        if tables:
            for tbl in tables:
                cols_str = ", ".join(tbl["columns"])
                st.markdown(
                    f'<div class="schema-pill">'
                    f'  <div style="display:flex;justify-content:space-between;">'
                    f'    <span class="schema-table-name">{html.escape(tbl["name"])}</span>'
                    f'    <span style="color:#6ee7b7;font-size:0.72rem;">{tbl["row_count"]} rows</span>'
                    f'  </div>'
                    f'  <div class="schema-cols">{html.escape(cols_str)}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
        else:
            st.caption("SQLite database not detected. Run scripts/seed_data.py.")

        st.markdown('<div class="sidebar-section-label">Active AI Pipeline</div>', unsafe_allow_html=True)
        model_name = (health or {}).get("reasoning_model", "llama-3.3-70b-versatile")
        embed_name = (health or {}).get("embedding_model", "BAAI/bge-small-en-v1.5")
        st.markdown(
            f'<div class="schema-pill">'
            f'  <div style="color:#cbd5e1;font-size:0.76rem;">LLM: <code>{html.escape(model_name)}</code></div>'
            f'  <div style="color:#98a3b8;font-size:0.74rem;margin-top:4px;">Embed: <code>{html.escape(embed_name)}</code></div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
        if st.button("Reset Conversation", use_container_width=True):
            st.session_state["messages"] = []
            st.rerun()


def render_hero(health: Optional[Dict[str, Any]]) -> None:
    if health:
        api_dot, api_txt = "dot-emerald", "Engine Online"
        groq_dot = "dot-emerald" if health.get("groq_configured") else "dot-amber"
        groq_txt = "Groq Ready" if health.get("groq_configured") else "Add GROQ_API_KEY"
        pdf_cnt = len(health.get("indexed_pdfs", []))
        tbl_cnt = len(health.get("database_tables", []))
        meta_pill = f'<span class="status-pill">{pdf_cnt} PDFs · {tbl_cnt} SQL Tables</span>'
    else:
        api_dot, api_txt = "dot-rose", "Backend Offline"
        groq_dot, groq_txt = "dot-rose", "Waiting for API"
        meta_pill = ""

    st.markdown(
        f'<div class="omni-hero">'
        f'  <div>'
        f'    <div class="omni-brand-title">OmniContext</div>'
        f'    <div class="omni-brand-sub">Autonomous Multi-Agent Hybrid RAG &amp; Read-Only SQL Workspace</div>'
        f'  </div>'
        f'  <div class="omni-status-group">'
        f'    <span class="status-pill"><span class="dot {api_dot}"></span>{api_txt}</span>'
        f'    <span class="status-pill"><span class="dot {groq_dot}"></span>{groq_txt}</span>'
        f'    {meta_pill}'
        f'  </div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def main() -> None:
    inject_css()

    if "messages" not in st.session_state:
        st.session_state["messages"] = []

    health = fetch_health()
    schema = fetch_schema() if health else None

    render_sidebar(health, schema)
    render_hero(health)

    if health and not health.get("groq_configured"):
        st.warning(
            "GROQ_API_KEY is not set in your `.env` file. Add your key and restart the backend to run queries."
        )
    elif not health:
        st.error(
            f"Cannot connect to FastAPI backend at `{BACKEND_URL}`. Start the backend with `uvicorn backend.main:app --reload --port 8000`."
        )

    if not st.session_state["messages"]:
        st.markdown(
            '<div class="welcome-card">'
            '  <div class="welcome-eyebrow">LangGraph · LlamaIndex · Read-Only SQL</div>'
            '  <h1 class="welcome-title">Reason across policies and live data in one pass.</h1>'
            '  <p class="welcome-desc">'
            '    Ask complex operational questions that require reading PDF policy manuals and querying '
            '    relational records simultaneously. Watch every routing decision, vector match, and SQL '
            '    self-correction step execute in real time.'
            '  </p>'
            '</div>',
            unsafe_allow_html=True,
        )

        cols = st.columns(2, gap="medium")
        for idx, (tag, prompt_text) in enumerate(DEMO_PROMPTS):
            with cols[idx % 2]:
                if st.button(f"{tag}\n\n{prompt_text}", key=f"demo_{idx}", use_container_width=True):
                    st.session_state["pending_query"] = prompt_text
                    st.rerun()

    for msg in st.session_state["messages"]:
        with st.chat_message(msg["role"]):
            if msg["role"] == "assistant":
                route = str(msg.get("route", "hybrid")).lower()
                st.markdown(
                    f'<span class="route-badge route-{html.escape(route)}">ROUTE · {html.escape(route)}</span>',
                    unsafe_allow_html=True,
                )
                st.markdown(msg["content"])
                render_evidence_tabs(msg)
            else:
                st.markdown(msg["content"])

    user_input = st.chat_input("Ask across policy PDFs and SQL records...")
    pending = st.session_state.pop("pending_query", None)
    active_query = pending or user_input

    if active_query:
        st.session_state["messages"].append({"role": "user", "content": active_query})
        with st.chat_message("user"):
            st.markdown(active_query)

        with st.chat_message("assistant"):
            live_trace_box = st.empty()
            try:
                result = stream_query_execution(active_query, live_trace_box)
                route = str(result.get("route", "hybrid")).lower()
                answer_text = result.get("final_answer", "")

                st.markdown(
                    f'<span class="route-badge route-{html.escape(route)}">ROUTE · {html.escape(route)}</span>',
                    unsafe_allow_html=True,
                )
                st.write_stream(typing_stream(answer_text))
                render_evidence_tabs(result)

                st.session_state["messages"].append(
                    {
                        "role": "assistant",
                        "content": answer_text,
                        "route": route,
                        "sql_query": result.get("sql_query"),
                        "sql_columns": result.get("sql_columns", []),
                        "sql_rows": result.get("sql_rows", []),
                        "sql_error": result.get("sql_error"),
                        "citations": result.get("citations", []),
                        "reasoning_trace": result.get("reasoning_trace", []),
                    }
                )
            except Exception as exc:
                live_trace_box.empty()
                st.error(f"Pipeline Error: {exc}")


if __name__ == "__main__":
    main()
