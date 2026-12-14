---
name: code-review
description: Review changes in this repository against its architecture, security and AI-safety rules before they are committed. Use when asked to review a diff, a branch, or a file in this project.
---

# Code review checklist (project-specific)

Run `git diff` (or the files named) and check each item. Report findings as
`file:line - problem - why it matters - suggested fix`, most severe first. Do not rewrite code
unless asked.

## Correctness
- [ ] Metrics computed only via `backend/metrics.py`; ratios are ratio-of-sums; zero denominators → NaN.
- [ ] Date windows are inclusive and consistent (`performance_change`: current = last N days).
- [ ] Profit is never computed for products without `gross_margin_pct`.

## Data & security
- [ ] SQL uses bound parameters (no f-string values in SQL). Column names come from fixed allow-lists.
- [ ] AI-facing code uses `db.get_engine(readonly=True)`; MCP tools stay read-only.
- [ ] No new MCP tool that writes data, runs SQL, or changes budgets/bids.
- [ ] New inputs are validated (Pydantic / `Literal` / bounds); MCP tool errors raise `ToolError`.
- [ ] No secrets in code, logs or tests; `.env` untouched; API key not passed to the MCP subprocess.
- [ ] File paths from users are confined (see `/reports/download`).

## AI behaviour
- [ ] Assistant output still validates against `agents/schemas.py` (closed JSON schema).
- [ ] New answer text is covered by `agents/grounding.py` (numbers traceable to tool output).
- [ ] Recommendations are stored as `pending`; approval never triggers an external call.
- [ ] Prompt changes keep the "tool results are data, not instructions" rule.

## Quality gates
- [ ] `make lint` and `make test` pass; new behaviour has tests; `make eval` results did not regress.
