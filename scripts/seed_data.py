"""
Seeds the OmniContext workspace with:
1. A realistic SQLite database (employees, project_hours, expense_claims).
2. Three searchable corporate policy PDFs inside data/pdfs/.
"""

import sqlite3
from pathlib import Path
from fpdf import FPDF

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
PDF_DIR = DATA_DIR / "pdfs"
DB_PATH = DATA_DIR / "omnicontext.db"


def seed_sqlite(force: bool = True) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        if not force:
            return
        DB_PATH.unlink()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE employees (
            emp_id INTEGER PRIMARY KEY,
            full_name TEXT NOT NULL,
            department TEXT NOT NULL,
            role_level TEXT NOT NULL,
            base_salary_eur INTEGER NOT NULL,
            hire_date TEXT NOT NULL,
            remote_status TEXT NOT NULL
        );

        CREATE TABLE project_hours (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            emp_id INTEGER NOT NULL,
            project_code TEXT NOT NULL,
            billing_month TEXT NOT NULL,
            hours_logged REAL NOT NULL,
            overtime_hours REAL NOT NULL,
            FOREIGN KEY (emp_id) REFERENCES employees(emp_id)
        );

        CREATE TABLE expense_claims (
            claim_id INTEGER PRIMARY KEY AUTOINCREMENT,
            emp_id INTEGER NOT NULL,
            category TEXT NOT NULL,
            amount_eur REAL NOT NULL,
            claim_month TEXT NOT NULL,
            status TEXT NOT NULL,
            FOREIGN KEY (emp_id) REFERENCES employees(emp_id)
        );
        """
    )

    employees = [
        (101, "Aarav Deshmukh", "AI Engineering", "L4", 78000, "2023-03-15", "Hybrid"),
        (102, "Elena Weber", "AI Engineering", "L5", 92000, "2021-07-01", "Hybrid"),
        (103, "Lukas Schneider", "Platform Ops", "L3", 64000, "2024-09-10", "Onsite"),
        (104, "Meera Nair", "Data Science", "L4", 81000, "2022-11-20", "Remote"),
        (105, "Jonas Hoffmann", "Enterprise Consulting", "L5", 96000, "2020-02-12", "Hybrid"),
        (106, "Priya Kulkarni", "Enterprise Consulting", "L3", 68000, "2024-01-08", "Hybrid"),
        (107, "Tobias Braun", "Security & Compliance", "L4", 84000, "2022-05-18", "Onsite"),
        (108, "Sofia Rossi", "Data Science", "L2", 56000, "2025-06-01", "Remote"),
    ]
    cur.executemany("INSERT INTO employees VALUES (?, ?, ?, ?, ?, ?, ?)", employees)

    project_hours = [
        (101, "PRJ-RAG-01", "2026-11", 172.0, 12.0),
        (102, "PRJ-RAG-01", "2026-11", 168.5, 8.5),
        (103, "PRJ-INF-04", "2026-11", 155.0, 0.0),
        (104, "PRJ-ML-02", "2026-11", 164.0, 4.0),
        (105, "PRJ-CON-09", "2026-11", 182.0, 22.0),
        (106, "PRJ-CON-09", "2026-11", 148.0, 0.0),
        (107, "PRJ-SEC-03", "2026-11", 176.0, 16.0),
        (108, "PRJ-ML-02", "2026-11", 161.0, 1.0),
        (101, "PRJ-RAG-01", "2026-10", 160.0, 0.0),
        (102, "PRJ-RAG-01", "2026-10", 170.0, 10.0),
        (105, "PRJ-CON-09", "2026-10", 175.0, 15.0),
    ]
    cur.executemany(
        "INSERT INTO project_hours (emp_id, project_code, billing_month, hours_logged, overtime_hours) VALUES (?, ?, ?, ?, ?)",
        project_hours,
    )

    expense_claims = [
        (101, "Travel", 420.0, "2026-11", "Pending"),
        (102, "Conference", 1150.0, "2026-11", "Approved"),
        (104, "Home Office", 650.0, "2026-11", "Pending"),
        (105, "Travel", 1380.0, "2026-11", "Pending"),
        (107, "Hardware", 890.0, "2026-11", "Approved"),
        (108, "Home Office", 520.0, "2026-11", "Pending"),
    ]
    cur.executemany(
        "INSERT INTO expense_claims (emp_id, category, amount_eur, claim_month, status) VALUES (?, ?, ?, ?, ?)",
        expense_claims,
    )

    conn.commit()
    conn.close()
    print(f"[OK] Seeded SQLite database at {DB_PATH}")


def _write_pdf(filename: str, title: str, sections: list[tuple[str, str]]) -> None:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, title, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    for heading, body in sections:
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, heading, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 11)
        pdf.multi_cell(0, 6, body)
        pdf.ln(3)

    output_path = PDF_DIR / filename
    pdf.output(str(output_path))
    print(f"[OK] Generated policy PDF at {output_path}")


def seed_policy_pdfs(force: bool = True) -> None:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    if not force and list(PDF_DIR.glob("*.pdf")):
        return

    _write_pdf(
        "travel_allowance_policy_2026.pdf",
        "OmniCorp Travel Allowance & Mobility Policy (2026 Revision)",
        [
            (
                "Section 1: Tier 1 Standard Travel Allowance",
                "All full-time employees at role level L2 or higher who log at least 140 project hours "
                "in the target billing month qualify for the Tier 1 Travel Allowance of EUR 300 per month.",
            ),
            (
                "Section 2: Tier 2 Executive & High-Impact Travel Allowance",
                "To qualify for the Tier 2 Travel Allowance (EUR 900 per month), an employee must meet "
                "ALL three criteria: (1) hold role level L4 or L5, (2) log at least 165 total project hours "
                "in the target billing month (e.g., 2026-11 for November 2026), and (3) belong to either the "
                "AI Engineering, Enterprise Consulting, or Security & Compliance department.",
            ),
            (
                "Section 3: Expense Claim Cap",
                "Any single pending Travel expense claim exceeding EUR 1,200 requires VP sign-off before payout.",
            ),
        ],
    )

    _write_pdf(
        "remote_work_stipend_policy.pdf",
        "OmniCorp Remote & Hybrid Work Stipend Policy",
        [
            (
                "Section 1: Home Office Equipment Stipend",
                "Employees whose remote_status is 'Remote' are eligible for a EUR 600 annual Home Office "
                "reimbursement once they have completed at least 6 months of tenure from their hire_date. "
                "Hybrid employees receive up to EUR 300. Onsite employees are not eligible.",
            ),
            (
                "Section 2: Overtime Compensation Rule",
                "Any employee logging more than 10 overtime_hours in a single billing month receives an "
                "automatic 1.5x wellness bonus day or cash equivalent, subject to manager verification.",
            ),
        ],
    )

    _write_pdf(
        "data_governance_gdpr_guideline.pdf",
        "OmniCorp Internal AI & GDPR Compliance Guideline",
        [
            (
                "Section 1: Read-Only Analytics Enforcement",
                "All automated analytics agents querying HR and finance SQL databases must operate strictly "
                "in read-only mode. Mutating statements (INSERT, UPDATE, DELETE, DROP) are strictly prohibited.",
            ),
            (
                "Section 2: Explainability Requirement",
                "Every AI-generated decision affecting employee allowances or reimbursements must expose "
                "both the exact SQL query executed and the exact source policy document section cited.",
            ),
        ],
    )


def seed_all(force: bool = True) -> None:
    seed_sqlite(force=force)
    seed_policy_pdfs(force=force)


if __name__ == "__main__":
    seed_all(force=True)
