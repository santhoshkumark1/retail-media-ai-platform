# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this is
Internal AI enablement app for retail media teams: synthetic Amazon/Walmart/Target campaign data →
validated ingestion → PostgreSQL → metrics → Streamlit dashboard, FastAPI, an MCP analytics server,
an LLM-powered campaign assistant (Anthropic or OpenAI, set by `LLM_PROVIDER`) with human-approved recommendations, reports and evals.
**All campaign data is synthetic and all retailer APIs are simulated.** Never describe them as real.

## Commands
- Setup: `make setup` · seed DB: `make seed` · regenerate data: `make data`
- Run: `make api` (FastAPI :8000), `make app` (Streamlit :8501), `make mcp` (MCP server, stdio)
- Quality gates (run before saying work is done): `make lint` and `make test`
- Evals: `make eval` (offline, free), `make estimate` (cost estimate, free), `make compare`.
  `make eval-llm` / `--mode llm` makes paid API calls; ask the user first.

## Architecture rules
- Metric math lives ONLY in `backend/metrics.py` (ratio of sums; safe division → NaN, never 0/inf).
- Analytics queries live in `backend/analytics.py`, use bound parameters, default to the read-only engine.
- The AI layer reaches data ONLY through MCP tools in `mcp_server/server.py`. Do not add a raw-SQL tool,
  a write tool, or any tool that changes budgets/bids. Tool input errors raise `ToolError`.
- Recommendations are saved as `pending`; only a human decision changes status; nothing is executed.
- Every number shown by the assistant must be traceable to a tool result (`agents/grounding.py`).
- `evaluations/reference.py` must stay independent of `backend/` (it is the ground truth for evals).
- System prompts are versioned files in `prompts/versions/`. Add a new version instead of editing an old one.
- Eval cases with `split: held_out` are for reporting only: never edit a prompt to fix a held-out failure.
- If a check (not the model or prompt) was wrong, fix it, add a test, and re-run with `--only <ids> --reason "..."`;
  the merge is recorded in the result file. Re-run everything when a shared checker such as grounding changes.
- Never invent eval scores. A prompt version without a saved LLM-mode run is shown as "not measured".

## Conventions
- Python 3.11, ruff (line length 140). Type hints on public functions. Docstrings explain *why*.
- New features need tests in `tests/`; MCP changes need a test in `tests/test_mcp_server.py`.
- Secrets come from environment variables (`.env`, never committed). Do not read or print `.env`.
- Keep it explainable: prefer a clear function over a framework.

## Project skills (.claude/skills)
`campaign-analysis`, `report-generation`, `code-review`, `testing`; see docs/CLAUDE_CODE_SKILLS.md.
