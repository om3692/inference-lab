# OmniContext: Multi-Agent Hybrid RAG and SQL Workspace

OmniContext is an autonomous multi-agent reasoning workspace designed to eliminate manual cross-referencing between unstructured corporate policy documents (PDFs) and structured enterprise databases (SQL). Built with LangGraph, LlamaIndex, ChromaDB, local HuggingFace embeddings, and a read-only SQLite execution sandbox with autonomous self-correction, it resolves hybrid queries while streaming a transparent, auditable reasoning trace to a dark-mode glassmorphic UI.

![OmniContext Architecture](outputs/architecture.svg)

---

## Key Engineering Highlights

1. **Sequential Hybrid Grounding (`RAG -> SQL`)**: Hybrid queries run semantic policy retrieval first so extracted policy thresholds, role levels, and department rules are injected directly into the Text-to-SQL prompt before generating SQL `WHERE` clauses.
2. **Immutable LangGraph State via Reducers**: Uses `typing.TypedDict` with `Annotated[List[Dict[str, Any]], operator.add]` for the reasoning trace, preventing state-mutation bugs across async graph transitions.
3. **Defense-in-Depth Read-Only SQL Sandbox**: Enforces both RFC 8089 SQLite read-only URI connections (`?mode=ro`) and pre-execution regex guards blocking `INSERT`, `UPDATE`, `DELETE`, `DROP`, `PRAGMA`, and multi-statement injection. Failed queries trigger an autonomous `sql_fix_node` retry loop (up to 3 attempts).
4. **Local Privacy-First Vector Retrieval**: Embeddings run locally via `BAAI/bge-small-en-v1.5` persisted in ChromaDB (`LlamaSettings.llm = None`), supporting GDPR-aligned deployments without external embedding API calls.
5. **Rate-Limit Resilience**: Wraps Groq API calls with `tenacity` exponential backoff while failing fast on configuration errors.

---

## Verified Sample Implementation Output

Pre-verified execution outputs against the bundled dataset (`data/omnicontext.db` and `data/pdfs/`) are included in [`outputs/sample_execution_report.md`](outputs/sample_execution_report.md), [`outputs/demo_preview.html`](outputs/demo_preview.html), and [`outputs/verification_log.txt`](outputs/verification_log.txt).

**Sample Hybrid Query:** *"Which employees are eligible for the Tier 2 travel allowance based on November 2026 project hours?"*

| full_name | department | role_level | hours_logged |
| :--- | :--- | :--- | :--- |
| Jonas Hoffmann | Enterprise Consulting | L5 | 182.0 |
| Tobias Braun | Security & Compliance | L4 | 176.0 |
| Aarav Deshmukh | AI Engineering | L4 | 172.0 |
| Elena Weber | AI Engineering | L5 | 168.5 |

---

## Project Structure

```text
omnicontext/
├── .env.example                     # API key & model configuration template
├── .gitignore                       # Excludes .env, .venv, Chroma cache
├── .vscode/                         # Pre-configured VS Code tasks & debugger
├── requirements.txt                 # Strictly pinned Pydantic v2 dependencies
├── docker-compose.yml               # Multi-container backend + frontend stack
├── start_windows.bat                # Double-click Windows launcher
├── start_local.ps1                  # One-command PowerShell setup & launcher
├── start_local.sh                   # One-command Linux/macOS setup & launcher
├── data/
│   ├── omnicontext.db               # Pre-seeded SQLite database (3 tables)
│   └── pdfs/                        # Pre-seeded corporate policy PDFs (3 docs)
├── outputs/
│   ├── architecture.svg             # System architecture diagram
│   ├── demo_preview.html            # Standalone visual implementation showcase
│   ├── sample_execution_report.md   # Verified SQL + policy citation outputs
│   └── verification_log.txt         # Automated unit test verification output
├── backend/                         # FastAPI + LangGraph + RAG + SQL engines
├── frontend/                        # Glassmorphic Streamlit UI + custom CSS
├── scripts/                         # Data seeder & 12-query benchmark harness
└── tests/                           # Automated unit tests for SQL safety & data
```

---

## Quickstart in VS Code (Windows / Linux / macOS)

1. Open the `omnicontext` folder in VS Code.
2. Copy `.env.example` to `.env` and add your free Groq API key from `https://console.groq.com/keys`:
   ```powershell
   Copy-Item .env.example .env
   ```
3. **One-Command Launch (auto-creates `.venv`, installs dependencies, starts Backend + UI):**
   - **Windows (VS Code Terminal):** `powershell -ExecutionPolicy Bypass -File .\start_local.ps1` *(or double-click `start_windows.bat`)*
   - **Linux/macOS:** `bash start_local.sh`
4. Open the app at `http://localhost:8501` (API Swagger docs at `http://127.0.0.1:8000/docs`).

### Docker Deployment

```bash
cp .env.example .env   # Add your GROQ_API_KEY
docker compose up --build
```

---

## Running Tests & Empirical Benchmark

```powershell
# Automated core safety & schema tests
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# 12-query routing, SQL, citation, and latency benchmark (while backend is running)
.\.venv\Scripts\python.exe scripts/evaluate_system.py
```

---

## Push to GitHub

```powershell
git init
git add .
git commit -m "Initial commit: OmniContext Multi-Agent Hybrid RAG and SQL Workspace"
git branch -M main
git remote add origin https://github.com/<your-username>/omnicontext.git
git push -u origin main
```
