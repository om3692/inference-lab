from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class Citation(BaseModel):
    source: str
    page: str = "N/A"
    score: float = 0.0
    snippet: str


class TraceEvent(BaseModel):
    step: str
    status: Literal["running", "completed", "warning", "error"]
    title: str
    detail: str
    duration_ms: float = 0.0
    payload: Optional[Dict[str, Any]] = None


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=2000)


class QueryResponse(BaseModel):
    query: str
    route: str
    final_answer: str
    sql_query: Optional[str] = None
    sql_columns: List[str] = Field(default_factory=list)
    sql_rows: List[List[Any]] = Field(default_factory=list)
    sql_error: Optional[str] = None
    citations: List[Citation] = Field(default_factory=list)
    reasoning_trace: List[TraceEvent] = Field(default_factory=list)


class TableMeta(BaseModel):
    name: str
    row_count: int
    columns: List[str]


class SchemaResponse(BaseModel):
    database_ready: bool
    tables: List[TableMeta]


class HealthResponse(BaseModel):
    status: str
    database_ready: bool
    database_tables: List[str]
    indexed_pdfs: List[str]
    groq_configured: bool
    reasoning_model: str
    embedding_model: str
