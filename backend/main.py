import warnings
warnings.filterwarnings("ignore", message=".*allowed_objects.*")
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from backend.agent_graph import agent_graph, make_initial_state
from backend.config import settings
from backend.rag_engine import rag_engine
from backend.schemas import (
    Citation,
    HealthResponse,
    QueryRequest,
    QueryResponse,
    SchemaResponse,
    TableMeta,
    TraceEvent,
)
from backend.sql_engine import sql_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("omnicontext.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.pdf_dir.mkdir(parents=True, exist_ok=True)
    settings.chroma_dir.mkdir(parents=True, exist_ok=True)
    if settings.auto_seed and (not settings.db_path.exists() or not rag_engine.list_pdfs()):
        try:
            from scripts.seed_data import seed_all

            logger.info("AUTO_SEED enabled: initializing demo SQLite database and policy PDFs...")
            await asyncio.to_thread(seed_all, False)
        except Exception as exc:
            logger.warning("Auto-seed skipped: %s", exc)
    yield


app = FastAPI(
    title="OmniContext Hybrid RAG & SQL API",
    version="1.0.0",
    description="Autonomous Multi-Agent Workspace powered by LangGraph, LlamaIndex, ChromaDB, and Groq.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    return {"status": "OmniContext API running", "ui": "http://localhost:8501", "docs": "http://127.0.0.1:8000/docs"}


@app.get("/api/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    tables = await asyncio.to_thread(sql_engine.list_tables)
    pdfs = await asyncio.to_thread(rag_engine.list_pdfs)
    key = (settings.groq_api_key or "").strip()
    return HealthResponse(
        status="ok",
        database_ready=bool(tables),
        database_tables=tables,
        indexed_pdfs=pdfs,
        groq_configured=bool(key and key != "your_groq_api_key_here"),
        reasoning_model=settings.groq_reasoning_model,
        embedding_model=settings.embedding_model,
    )


@app.get("/api/schema", response_model=SchemaResponse)
async def get_schema() -> SchemaResponse:
    meta = await asyncio.to_thread(sql_engine.get_table_metadata)
    return SchemaResponse(
        database_ready=bool(meta),
        tables=[TableMeta(**m) for m in meta],
    )


@app.post("/api/upload-pdf")
async def upload_pdf(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only .pdf files are supported.")

    safe_name = Path(file.filename).name
    settings.pdf_dir.mkdir(parents=True, exist_ok=True)
    target_path = settings.pdf_dir / safe_name

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")

    target_path.write_bytes(content)
    chunk_count = await asyncio.to_thread(rag_engine.rebuild_index)

    return {
        "status": "indexed",
        "filename": safe_name,
        "total_chunks": chunk_count,
        "indexed_pdfs": rag_engine.list_pdfs(),
    }


@app.delete("/api/pdfs/{filename}")
async def delete_pdf(filename: str):
    safe_name = Path(filename).name
    target_path = settings.pdf_dir / safe_name
    if not target_path.exists():
        raise HTTPException(status_code=404, detail=f"Document '{safe_name}' not found.")

    target_path.unlink()
    chunk_count = await asyncio.to_thread(rag_engine.rebuild_index)
    return {
        "status": "deleted",
        "filename": safe_name,
        "total_chunks": chunk_count,
        "indexed_pdfs": rag_engine.list_pdfs(),
    }


@app.post("/api/query", response_model=QueryResponse)
async def run_query(payload: QueryRequest) -> QueryResponse:
    try:
        final_state = await agent_graph.ainvoke(make_initial_state(payload.query))
    except Exception as exc:
        logger.exception("Agent pipeline error")
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return QueryResponse(
        query=payload.query,
        route=final_state.get("route", "unknown"),
        final_answer=final_state.get("final_answer", ""),
        sql_query=final_state.get("sql_query") or None,
        sql_columns=final_state.get("sql_columns", []),
        sql_rows=final_state.get("sql_rows", []),
        sql_error=final_state.get("sql_error") or None,
        citations=[Citation(**c) for c in final_state.get("rag_citations", [])],
        reasoning_trace=[TraceEvent(**t) for t in final_state.get("reasoning_trace", [])],
    )


@app.websocket("/ws/query")
async def websocket_query(ws: WebSocket):
    """Streams live LangGraph node updates to power the real-time Reasoning Trace UI."""
    await ws.accept()
    try:
        while True:
            incoming = await ws.receive_json()
            query_text = str(incoming.get("query", "")).strip()
            if len(query_text) < 2:
                await ws.send_json({"type": "error", "message": "Query must be at least 2 characters."})
                continue

            await ws.send_json({"type": "start", "query": query_text})
            accumulated = dict(make_initial_state(query_text))
            all_traces = []

            try:
                async for event in agent_graph.astream(
                    make_initial_state(query_text), stream_mode="updates"
                ):
                    for node_name, node_output in event.items():
                        if not node_output:
                            continue
                        new_traces = node_output.get("reasoning_trace", [])
                        all_traces.extend(new_traces)

                        for k, v in node_output.items():
                            if k != "reasoning_trace":
                                accumulated[k] = v

                        for trace in new_traces:
                            await ws.send_json(
                                {
                                    "type": "trace",
                                    "node": node_name,
                                    "event": trace,
                                }
                            )

                await ws.send_json(
                    {
                        "type": "final",
                        "data": {
                            "query": query_text,
                            "route": accumulated.get("route", "unknown"),
                            "final_answer": accumulated.get("final_answer", ""),
                            "sql_query": accumulated.get("sql_query") or None,
                            "sql_columns": accumulated.get("sql_columns", []),
                            "sql_rows": accumulated.get("sql_rows", []),
                            "sql_error": accumulated.get("sql_error") or None,
                            "citations": accumulated.get("rag_citations", []),
                            "reasoning_trace": all_traces,
                        },
                    }
                )
            except Exception as exc:
                logger.exception("WebSocket agent execution failed")
                await ws.send_json({"type": "error", "message": str(exc)})

    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected.")
