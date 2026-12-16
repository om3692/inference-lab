# OmniContext Verified Implementation Output

All SQL queries and tabular outputs below were executed directly against the bundled read-only database (`data/omnicontext.db`) and cross-referenced with the bundled policy PDFs in `data/pdfs/`.

---

## Example 1 — Hybrid Query (Policy RAG + Read-Only SQL)
**Prompt:** *"Which employees are eligible for the Tier 2 travel allowance based on November 2026 project hours?"*

**Route:** `HYBRID` (`router_node -> rag_node -> sql_gen_node -> sql_exec_node -> synthesizer_node`)

**Policy Citation (`travel_allowance_policy_2026.pdf`, Section 2):**
> Tier 2 Travel Allowance (EUR 900/month) requires ALL three criteria: (1) role level L4 or L5, (2) at least 165 project hours in the target billing month (`2026-11`), and (3) department in AI Engineering, Enterprise Consulting, or Security & Compliance.

**Executed Read-Only SQL:**
```sql
SELECT e.full_name, e.department, e.role_level, p.hours_logged
FROM employees e
JOIN project_hours p ON e.emp_id = p.emp_id
WHERE p.billing_month = '2026-11'
  AND e.role_level IN ('L4', 'L5')
  AND p.hours_logged >= 165
  AND e.department IN ('AI Engineering', 'Enterprise Consulting', 'Security & Compliance')
ORDER BY p.hours_logged DESC
```

**Verified Database Output (4 eligible employees):**

| full_name | department | role_level | hours_logged |
| :--- | :--- | :--- | :--- |
| Jonas Hoffmann | Enterprise Consulting | L5 | 182.0 |
| Tobias Braun | Security & Compliance | L4 | 176.0 |
| Aarav Deshmukh | AI Engineering | L4 | 172.0 |
| Elena Weber | AI Engineering | L5 | 168.5 |

*(Note: Meera Nair logged 164.0 hours in Data Science and is correctly excluded on both department and hour thresholds.)*

---

## Example 2 — Hybrid Compliance Audit (Expense Caps)
**Prompt:** *"Which pending expense claims require VP sign-off or violate the Home Office stipend policy?"*

**Policy Citations:**
- `travel_allowance_policy_2026.pdf` (Section 3): Pending Travel claims exceeding EUR 1,200 require VP sign-off.
- `remote_work_stipend_policy.pdf` (Section 1): Remote employees have a EUR 600 annual Home Office cap; Hybrid EUR 300.

**Executed Read-Only SQL:**
```sql
SELECT e.full_name, e.remote_status, c.category, c.amount_eur, c.status
FROM expense_claims c
JOIN employees e ON c.emp_id = e.emp_id
WHERE c.status = 'Pending'
  AND (
      (c.category = 'Travel' AND c.amount_eur > 1200)
      OR (c.category = 'Home Office' AND e.remote_status = 'Remote' AND c.amount_eur > 600)
      OR (c.category = 'Home Office' AND e.remote_status = 'Hybrid' AND c.amount_eur > 300)
  )
ORDER BY c.amount_eur DESC
```

**Verified Database Output (2 flagged claims):**

| full_name | remote_status | category | amount_eur | status |
| :--- | :--- | :--- | :--- | :--- |
| Jonas Hoffmann | Hybrid | Travel | 1380.0 | Pending |
| Meera Nair | Remote | Home Office | 650.0 | Pending |

---

## Example 3 — Pure SQL Analytics
**Prompt:** *"Rank each department by total project hours and overtime hours logged in 2026-11."*

**Route:** `SQL` (`router_node -> sql_gen_node -> sql_exec_node -> synthesizer_node`)

**Executed Read-Only SQL:**
```sql
SELECT e.department,
       ROUND(SUM(p.hours_logged), 1) AS total_hours,
       ROUND(SUM(p.overtime_hours), 1) AS total_overtime
FROM employees e
JOIN project_hours p ON e.emp_id = p.emp_id
WHERE p.billing_month = '2026-11'
GROUP BY e.department
ORDER BY total_hours DESC
```

**Verified Database Output:**

| department | total_hours | total_overtime |
| :--- | :--- | :--- |
| AI Engineering | 340.5 | 20.5 |
| Enterprise Consulting | 330.0 | 22.0 |
| Data Science | 325.0 | 5.0 |
| Security & Compliance | 176.0 | 16.0 |
| Platform Ops | 155.0 | 0.0 |
