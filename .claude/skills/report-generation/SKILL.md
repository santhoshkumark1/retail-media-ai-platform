---
name: report-generation
description: Generate, verify and explain the weekly retail media performance report (Excel workbook + executive summary). Use when asked for a weekly report, a performance summary for leadership, or to check that report numbers are correct.
---

# Report generation

## Generate
- Latest complete week: `.venv/bin/python -m workflows.reporting`
- Specific week (week ends Sunday): `.venv/bin/python -m workflows.reporting --week-end 2026-11-29`
- Through the scheduler's manual path (records a `report_runs` row): `make report`
Outputs land in `reports/weekly_report_<week_end>.xlsx` and `..._executive_summary.md`.

## Verify before sharing
1. Open the summary markdown and confirm the period dates.
2. Cross-check headline numbers against the independent reference:
   `.venv/bin/python -m evaluations.reference` → `weekly` block (spend, revenue, ROAS must match
   to the displayed precision).
3. Confirm the workbook has the sheets: Executive Summary, KPIs, Retailers, Campaigns,
   Underperformers, Declining WoW, Recommendations, Data Notes.
4. The summary must say the data is synthetic and that no budget changes are made automatically.

## Changing the report
Edit `workflows/reporting.py`. Keep the executive summary template-driven (every number from
`analytics`), keep the "Data Notes" sheet, then run `make test` (see `tests/test_analytics_reporting.py`).
