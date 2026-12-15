# Final Implementation Report

Date: 2026-12-14 · Environment: macOS, Python 3.11.x, PostgreSQL 14 (local), anthropic SDK 2.20.0, mcp SDK 2.3.0.


> **Update (2026-12-14):** three versioned system prompts (`prompts/versions/` v1 basic, v2 structured, v3
> few-shot), a 28-case eval set split into 18 dev and 10 held-out cases with new check types, a prompt comparison
> report and a Claude-mode cost estimate were added. Tests are now 66. The current numbers are in the README;
> the sections below describe the original build and keep its original numbers.

## 1. Requirement status

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | Synthetic Amazon/Walmart/Target dataset | Done | `data/generate_synthetic_data.py` (seed 42): 3,276 rows, 36 campaigns, 2026-09-01 → 2026-11-30 |
| 2 | Ingestion: CSV, Excel, simulated REST APIs + validation → PostgreSQL | Done | `backend/ingestion.py`, `backend/validation.py`, `backend/retailer_api.py`; messy sample: 13 rows → 6 loaded, 7 rejected with 7 distinct reasons |
| 3 | ROAS, CTR, CPC, CVR, ACoS, profitability | Done | `backend/metrics.py`; profit only where margin exists (84.6% of spend covered) |
| 4 | Streamlit dashboard with filters | Done | `app/Dashboard.py` + 5 pages; screenshots in `screenshots/` |
| 5 | AI assistant for the 5 example questions | Done | All 5 answered, grounded (`tests/test_agent.py`) |
| 6 | Real MCP server + supported MCP client | Done | `mcp_server/server.py` (official `mcp` SDK, stdio, 7 tools); `agents/mcp_client.py` (`ClientSession` + `stdio_client`); `.mcp.json` for Claude Code |
| 7 | Prompt templates, structured JSON, tool calling, HITL, grounding, no execution | Done | `prompts/`, `agents/schemas.py`, `agents/grounding.py`, `backend/recommendations.py` |
| 8 | Excel reports + executive summary, scheduled + manual | Done | `workflows/reporting.py`, `workflows/scheduler.py` (cron, `--run-now`) |
| 9 | Evaluation framework | Done | `evaluations/` (14 cases × 3 runs, independent reference) |
| 10 | Tokens, cost, latency, errors, logs; measured vs estimated | Done | `backend/observability.py`, `llm_calls`/`tool_calls` tables, `logs/agent.jsonl`, Observability page |
| 11 | Env secrets, input validation, read-only AI DB, injection protection, errors | Done | See README → Security considerations |
| 12 | Unit + integration tests | Done | 56 tests |
| - | Repo structure, Docker, compose, CI, `.claude/`, CLAUDE.md, README | Done | Docker validated with `docker compose config` only (see §4) |

## 2. Actual results

**Tests:** `56 passed` on SQLite and `56 passed` on PostgreSQL 14 with the `retail_readonly` role.
**Lint:** `ruff check .`: all checks passed.
**Streamlit:** all 6 pages execute without exceptions (`streamlit.testing.AppTest`) and were rendered in
headless Chrome for screenshots.
**API:** exercised live with uvicorn: health, metrics, upload, simulated retailer pull (360 Target rows across
pages, field mapping applied), 401 without the simulated key, 404 on path traversal, assistant, approvals, reports.

**Offline evaluation** (14 cases × 3 runs): numerical accuracy 100%, tool selection 100%, grounding 100%,
unsupported claims 0, consistency 100%, adversarial prompts blocked 4/4, latency p50 706 ms / max 987 ms (measured).

**Analytics findings on the synthetic data (all period totals):**
- Target leads on efficiency: ROAS 4.39x, ACoS 22.8%. Amazon leads on revenue ($384,056) at ROAS 2.62x and
  negative profit (−$13,769) where cost data exists.
- Lowest ROAS: AMZ-C007 0.60x, WMT-C004 0.77x, AMZ-C012 1.04x, WMT-C009 1.05x, WMT-C011 1.24x.
- Last 14 vs previous 14 days: WMT-C002 ROAS −38.7% (driver CVR), TGT-C005 ROAS −35.5% (driver CPC +45.5%),
  AMZ-C003 revenue −33.9% (driver CTR −43.1%). All three planted stories were recovered. Three more campaigns crossed the
  −20% threshold through random variation.

## 3. Bugs found and fixed while running the system
1. The first synthetic dataset was too low-volume, so noise produced 12 spurious "declines" and every campaign lost money. Volumes and basket size were recalibrated.
2. MCP SDK 2.x changes: `FastMCP` became `MCPServer`, result fields are snake_case, and non-`ToolError` exceptions are hidden from clients. Fixed so validation messages reach the model.
3. The SQL-keyword injection pattern blocked "Why did … performance drop?". Narrowed to `drop table` etc.
4. Blank cells were reported as type errors instead of missing values. Blanks are now normalized to missing first.
5. API-source upserts would have wiped `campaign_type`. Partial updates now preserve existing attributes.
6. Errors raised inside the MCP session surfaced as `ExceptionGroup` with no root cause. Now unwrapped for logs.
7. The weekly chart showed a false collapse caused by a one-day partial week. Partial weeks are now excluded and the exclusion is labelled.
8. KPI tiles truncated values and legend titles overlapped chart titles. Fixed with compact currency and a cleaned-up layout.
9. Re-asking a question queued duplicate pending recommendations. Now de-duplicated, with a test.

## 4. Not verified / limitations
- **Claude mode was not run against the live API** (no key in this environment). The full Claude tool loop,
  structured-output parsing, usage accounting and error path are tested with a fake client. Live behaviour and
  the Claude eval numbers are still to be measured.
- **Docker** was not started (the Docker daemon was not running). The compose file passes `docker compose config`; CI builds the image.
- **CI** has not been run on GitHub yet (no remote).
- No authentication on the API or dashboard. Heuristic injection screen. Grounding checks numbers, not reasoning.
- Requested OpenAI support: not implemented. The project uses the Anthropic Claude API (the requirement allowed either).

## 5. How to reproduce
```bash
make setup && cp .env.example .env
psql -U postgres -f database/init/01_roles.sql && make seed
make test && make lint && make eval
make api   # and in another terminal: make app
```
