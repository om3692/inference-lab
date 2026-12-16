"""Core automated unit tests for OmniContext SQL sandboxing & seeded workspace integrity."""

import unittest
from pathlib import Path
from backend.sql_engine import SQLEngine

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "omnicontext.db"
PDF_DIR = BASE_DIR / "data" / "pdfs"


class TestOmniContextCore(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = SQLEngine(db_path=DB_PATH)

    def test_seeded_database_and_pdfs_exist(self) -> None:
        self.assertTrue(DB_PATH.exists(), "Seeded SQLite DB should exist in data/omnicontext.db")
        tables = self.engine.list_tables()
        self.assertEqual(sorted(tables), ["employees", "expense_claims", "project_hours"])
        pdfs = sorted(p.name for p in PDF_DIR.glob("*.pdf"))
        self.assertEqual(len(pdfs), 3)

    def test_tier2_travel_allowance_hybrid_query(self) -> None:
        sql = """
        SELECT e.full_name, e.department, e.role_level, p.hours_logged
        FROM employees e
        JOIN project_hours p ON e.emp_id = p.emp_id
        WHERE p.billing_month = '2026-11'
          AND e.role_level IN ('L4', 'L5')
          AND p.hours_logged >= 165
          AND e.department IN ('AI Engineering', 'Enterprise Consulting', 'Security & Compliance')
        ORDER BY p.hours_logged DESC
        """
        _, cols, rows, err = self.engine.execute_readonly(sql)
        self.assertEqual(err, "")
        self.assertEqual(cols, ["full_name", "department", "role_level", "hours_logged"])
        names = [r[0] for r in rows]
        self.assertEqual(
            names,
            ["Jonas Hoffmann", "Tobias Braun", "Aarav Deshmukh", "Elena Weber"],
        )

    def test_sql_sanitizer_strips_markdown_fences(self) -> None:
        raw = "```sql\nSELECT COUNT(*) AS cnt FROM employees;\n```"
        clean, cols, rows, err = self.engine.execute_readonly(raw)
        self.assertEqual(err, "")
        self.assertEqual(clean, "SELECT COUNT(*) AS cnt FROM employees")
        self.assertEqual(rows, [[8]])

    def test_blocks_drop_and_multi_statement_injection(self) -> None:
        _, _, _, err = self.engine.execute_readonly("SELECT * FROM employees; DROP TABLE employees;")
        self.assertIn("blocked", err.lower())

    def test_blocks_mutating_statements(self) -> None:
        for bad_sql in [
            "DELETE FROM employees WHERE emp_id = 101",
            "UPDATE employees SET base_salary_eur = 999999",
            "INSERT INTO employees VALUES (999, 'X', 'Y', 'L5', 1, '2026-01-01', 'Remote')",
            "PRAGMA table_info(employees)",
        ]:
            _, _, _, err = self.engine.execute_readonly(bad_sql)
            self.assertNotEqual(err, "", f"Failed to block: {bad_sql}")


if __name__ == "__main__":
    unittest.main()
