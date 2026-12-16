import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Tuple
from backend.config import settings

FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA|VACUUM|REINDEX)\b",
    re.IGNORECASE,
)


class SQLEngine:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or settings.db_path

    def _connect_readonly(self) -> sqlite3.Connection:
        if not self.db_path.exists():
            raise FileNotFoundError(
                f"SQLite database not found at {self.db_path}. Run `python scripts/seed_data.py` first."
            )
        # RFC 8089 file URI safely handles Windows drive letters and spaces in folder paths
        uri = f"{self.db_path.resolve().as_uri()}?mode=ro"
        return sqlite3.connect(uri, uri=True, check_same_thread=False)

    def list_tables(self) -> List[str]:
        if not self.db_path.exists():
            return []
        with self._connect_readonly() as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
            ).fetchall()
            return [r[0] for r in rows]

    def get_table_metadata(self) -> List[Dict[str, Any]]:
        """Returns table names, row counts, and column lists for the UI schema explorer."""
        if not self.db_path.exists():
            return []
        result: List[Dict[str, Any]] = []
        with self._connect_readonly() as conn:
            for name in self.list_tables():
                count = conn.execute(f'SELECT COUNT(*) FROM "{name}";').fetchone()[0]
                cur = conn.execute(f'SELECT * FROM "{name}" LIMIT 0;')
                cols = [d[0] for d in (cur.description or [])]
                result.append({"name": name, "row_count": int(count), "columns": cols})
        return result

    def get_schema_summary(self) -> str:
        """Returns CREATE statements and 2 sample rows per table for LLM grounding."""
        if not self.db_path.exists():
            return "Database unavailable (empty workspace)."

        parts: List[str] = []
        with self._connect_readonly() as conn:
            tables = conn.execute(
                "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
            ).fetchall()

            if not tables:
                return "Database contains no tables."

            for name, create_sql in tables:
                parts.append(f"-- Table: {name}\n{create_sql};")
                sample = conn.execute(f'SELECT * FROM "{name}" LIMIT 2;').fetchall()
                cols = [d[0] for d in conn.execute(f'SELECT * FROM "{name}" LIMIT 0;').description]
                parts.append(f"-- Columns: {cols}\n-- Sample rows: {sample}\n")

        return "\n".join(parts)

    @staticmethod
    def sanitize_sql(raw_output: str) -> Tuple[str, str]:
        """
        Extracts SQL from LLM output and enforces read-only safety.
        Returns (cleaned_sql, error_message).
        """
        text = raw_output.strip()

        fenced = re.search(r"```(?:sql)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
        if fenced:
            text = fenced.group(1).strip()

        text = re.sub(r"^(?:sql\s*query\s*:|sql\s*:)\s*", "", text, flags=re.IGNORECASE).strip()
        text = text.rstrip(";").strip()

        if ";" in text:
            return "", "Multi-statement SQL queries are blocked for security."

        if not text:
            return "", "Generated SQL query was empty."

        if not re.match(r"^(SELECT|WITH)\b", text, re.IGNORECASE):
            return "", "Only read-only SELECT or WITH queries are permitted."

        forbidden = FORBIDDEN_SQL_PATTERN.search(text)
        if forbidden:
            return "", f"Blocked forbidden SQL keyword: {forbidden.group(1).upper()}."

        return text, ""

    def execute_readonly(self, raw_sql: str) -> Tuple[str, List[str], List[List[Any]], str]:
        """
        Sanitizes and executes a read-only query.
        Returns (clean_sql, columns, rows, error_message).
        """
        clean_sql, sanitize_err = self.sanitize_sql(raw_sql)
        if sanitize_err:
            return raw_sql, [], [], sanitize_err

        try:
            with self._connect_readonly() as conn:
                cursor = conn.execute(clean_sql)
                columns = [desc[0] for desc in (cursor.description or [])]
                rows = [list(row) for row in cursor.fetchmany(settings.max_sql_rows)]
                return clean_sql, columns, rows, ""
        except Exception as exc:
            return clean_sql, [], [], f"SQLite Execution Error: {exc}"


sql_engine = SQLEngine()
