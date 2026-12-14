# Implementation Plan

Written before coding, after inspecting the (empty) project directory and the local toolchain
(Python 3.11, PostgreSQL 14, Docker installed; no LLM API key in the environment).

## Guiding decisions

| Decision | Choice | Why |
|---|---|---|
| Database | PostgreSQL via SQLAlchemy (`DATABASE_URL`); SQLite allowed for unit tests | Production-like store, fast hermetic tests |
| AI data access | MCP tools only, backed by a **read-only** DB connection; no free-form SQL tool | Least privilege, no SQL injection surface |
| LLM | Anthropic Claude API (Messages API, manual tool loop) | Explicit, explainable loop with approval gate |
| No API key | Deterministic "offline" agent that routes questions to the same MCP tools | App and evals stay runnable and reproducible |
| Recommendations | Stored as `pending`; humans approve/reject; nothing is ever executed against a retailer | Human-in-the-loop, no real budget changes |
| UI ↔ logic | Streamlit and FastAPI both import the same `backend/` services | One source of truth for metrics |

## Build order

1. Synthetic dataset (seeded, clearly labelled) → `data/`
2. Validation + ingestion (CSV, Excel, simulated retailer REST API) → `backend/validation.py`, `backend/ingestion.py`
3. Metric calculations (ratio-of-sums, safe division, profitability only where margin exists) → `backend/metrics.py`
4. Analytics services (campaign table, retailer comparison, underperformers, period-over-period decline drivers)
5. Streamlit dashboard
6. FastAPI backend + simulated retailer API
7. MCP server exposing analytics tools; MCP client used by the agent
8. Campaign agent: prompt templates, tool calling, structured JSON output, grounding check, prompt-injection guard
9. Recommendation approval queue + observability (tokens, estimated cost, latency, errors)
10. Reporting workflow (Excel + executive summary), scheduler + manual run
11. Evaluation framework with an independent pandas reference implementation
12. Tests, Docker, CI, Claude Code skills, documentation, screenshots, final report
