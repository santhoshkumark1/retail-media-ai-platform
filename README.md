# AI-Powered Retail Media Analytics & Workflow Automation Platform

An internal AI enablement app for retail media teams. It ingests campaign data from Amazon, Walmart and
Target, validates it, calculates ROAS, CTR, CPC, conversion rate, ACoS and profitability, shows it in a
dashboard, and adds an AI campaign assistant. The assistant answers questions through **MCP tools**, grounds
every number in calculated metrics, and sends budget recommendations to a **human approval queue**.

> **Note on data and scope.** All campaign data is **synthetic** (seeded generator). Retailer APIs are **simulated**
> locally. There are no real retailer integrations and no production deployment. The Claude-powered mode is
> implemented and covered by tests that use a fake API client. It has **not** been run against the live API
> in this repository's recorded results, because no API key was available when they were generated (see
> [Evaluation results](#evaluation-results)).

![Dashboard](screenshots/01_dashboard.png)

---

## Business problem
Retail media managers run campaigns on several retailer networks. Each network exports data in its own
format, so weekly reporting is manual Excel work. Reports often average ratios incorrectly, and
"why did performance drop?" questions take hours of slicing. Teams want AI help but cannot accept
made-up numbers or an AI that changes budgets on its own.

## Solution
| Need | What the platform does |
|---|---|
| Messy multi-retailer data | One ingestion pipeline for CSV, Excel and (simulated) retailer REST APIs, with explicit validation and rejection reasons |
| Trustworthy metrics | One metric module, ratio-of-sums, safe division, profit only where cost data exists |
| Fast answers | Streamlit dashboard with filters, trends, retailer comparison, underperformer and decline watchlists |
| Natural-language questions | AI assistant → MCP server → read-only analytics tools → structured JSON answer with a grounding check |
| Safe recommendations | Recommendations are queued as *pending*; a named human approves or rejects; nothing is executed |
| Weekly reporting | Excel workbook + executive summary, on a schedule or on demand |
| Confidence in the AI | Evaluation suite against an independent reference implementation; token, cost and latency tracking |

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    CSV[CSV / Excel upload]
    API[Simulated retailer APIs<br/>Amazon · Walmart · Target]
  end
  CSV --> V[Validation<br/>backend/validation.py]
  API --> N[Field mapping] --> V
  V -->|clean rows| PG[(PostgreSQL)]
  V -->|rejected rows + reasons| IR[ingestion_runs audit]
  PG -->|read-only role| AN[Analytics + metrics<br/>backend/analytics.py · metrics.py]
  AN --> UI[Streamlit dashboard]
  AN --> FA[FastAPI REST]
  AN --> MCP[MCP server<br/>7 read-only tools]
  AN --> RW[Report workflow<br/>Excel + summary]
  SCH[Scheduler · cron] --> RW
  Q[User question] --> SEC[Sanitize + injection screen]
  SEC --> AG[Campaign agent]
  AG <-->|stdio MCP client| MCP
  AG <-->|tool calling + JSON schema| CL[Claude API<br/>or offline router]
  AG --> GR[Grounding check]
  GR --> ANS[Answer + key metrics]
  GR --> HQ[Approval queue: pending]
  HQ -->|human approve / reject| DEC[Decision log · no execution]
  AG --> OBS[(llm_calls · tool_calls · JSONL logs)]
```

**Why this shape:** the AI layer never touches SQL. It can only call MCP tools with validated
parameters, and those tools use a database role that cannot write. The same MCP server works from
this app, from Claude Code (`.mcp.json`) and from Claude Desktop.

## Key features
- **Synthetic dataset**: 36 campaigns × 91 days (3,276 rows) across 3 retailers, 10 products and 3 campaign types.
  It has planted stories: structurally low-ROAS campaigns, a CTR collapse (AMZ-C003), a conversion-rate drop
  (WMT-C002) and CPC inflation (TGT-C005). Two products deliberately lack cost data.
- **Validation**: missing values, wrong types, invalid dates, negative values, clicks > impressions, conversions > clicks,
  unknown retailers, exact duplicates, conflicting duplicates, inconsistent campaign attributes, oversized text and
  prompt-injection text inside data fields. Each rejected row carries a reason.
- **Metrics**: CTR, CPC, CVR, ROAS, ACoS, CPA, AOV and campaign profit (`revenue × margin − spend`), with
  `profit_coverage_pct` so incomplete profit is visible.
- **Decline diagnosis**: period-over-period decomposition, exact in log space.
  `Revenue = Impressions × CTR × CVR × AOV` and `ROAS = CVR × AOV / CPC` → the primary driver is named.
- **MCP server** (`mcp_server/server.py`) with `get_data_coverage`, `get_campaign_metrics`, `compare_retailers`,
  `find_underperforming_campaigns`, `analyze_performance_change`, `get_budget_review_candidates`, `generate_weekly_report`.
- **AI assistant**: Claude Messages API tool loop over MCP tools, reusable prompt templates, closed JSON-schema
  structured output validated with Pydantic, grounding check, server-side model fallback on refusals. Without an
  API key it runs an **offline deterministic agent** that uses the same tools.
- **Human-in-the-loop**: approval queue with reviewer name, note and timestamp. It de-duplicates pending items
  and exports approved items as an action list for a person to apply manually.
- **Reporting**: weekly Excel (8 sheets) + Markdown executive summary, scheduled with APScheduler cron and runnable on demand.
- **Custom "Signal" UI**: dark command-center theme (`.streamlit/config.toml` + `app/ui.py`), KPI cards with weekly
  sparklines and week-over-week change, stacked revenue area chart, spend-share donut, and a campaign bubble map
  (spend × ROAS × revenue) that highlights where budget leaks.
- **Observability**: per-request tokens (measured), estimated USD cost, latency, status, errors, per-tool latency, JSONL log.

## Screenshots
| | |
|---|---|
| ![Weekly trends](screenshots/02_weekly_trends.png) Weekly revenue and ROAS trends | ![Retailers](screenshots/03_retailer_comparison.png) Retailer comparison |
| ![Campaign map](screenshots/04_campaign_map.png) Campaign map: spend vs ROAS | ![Decline](screenshots/05_assistant_decline.png) AI assistant: decline diagnosis, grounded |
| ![Approvals](screenshots/06_recommendations.png) Human approval queue | ![Reports](screenshots/07_reports.png) Scheduled / manual reports |
| ![Ingestion](screenshots/08_data_ingestion.png) Ingestion with validation history | ![Observability](screenshots/09_observability.png) Token, cost and latency tracking |

## Installation

### Option A: Docker (Postgres + API + dashboard + scheduler)
```bash
cp .env.example .env          # optionally add ANTHROPIC_API_KEY
docker compose up --build
```
Dashboard: http://localhost:8501 · API docs: http://localhost:8000/docs. The API container creates the
schema and loads the synthetic data on first start.

### Option B: Local Python 3.11
```bash
make setup                    # venv + requirements-dev.txt
cp .env.example .env          # point DATABASE_URL / READONLY_DATABASE_URL at your Postgres
psql -U postgres -f database/init/01_roles.sql   # app role + read-only role + database
make seed                     # schema + synthetic data
make api                      # terminal 1 → :8000
make app                      # terminal 2 → :8501
```
To enable Claude, set `ANTHROPIC_API_KEY` in `.env`. `AGENT_MODE=auto` switches automatically.

### Use the MCP server from Claude Code
`.mcp.json` registers the server for this project. Open the repo in Claude Code, approve the
`retail-media-analytics` server, and ask, for example, "use the campaign-analysis skill: why did WMT-C002 decline?"

## API examples
```bash
curl localhost:8000/health
curl "localhost:8000/metrics/campaigns?sort_by=roas&ascending=true&limit=5"
curl "localhost:8000/metrics/retailers?start_date=2026-11-01&end_date=2026-11-30"
curl -X POST localhost:8000/ingest/upload -F file=@data/sample_uploads/messy_campaign_export.csv
curl -X POST localhost:8000/ingest/retailer/walmart -H 'content-type: application/json' \
     -d '{"start_date":"2026-11-01","end_date":"2026-11-30"}'
curl -X POST localhost:8000/assistant/ask -H 'content-type: application/json' \
     -d '{"question":"Why has campaign performance declined?"}'
curl "localhost:8000/recommendations?status=pending"
curl -X POST localhost:8000/recommendations/1/decision -H 'content-type: application/json' \
     -d '{"status":"approved","reviewer":"Jane Analyst","note":"agree"}'
curl -X POST localhost:8000/reports/weekly
curl localhost:8000/observability/llm-calls
```
Example (abridged) `POST /assistant/ask` response:
```json
{
  "mode": "offline", "intent": "best_retailer", "status": "ok",
  "answer": {
    "answer": "Target performs best on efficiency with ROAS 4.39x. ...",
    "key_metrics": [{"name": "roas", "entity": "Target", "value": 4.3888, "source_tool": "compare_retailers"}],
    "recommendations": [], "caveats": ["Synthetic demo data.", "Profit covers only products with cost data."]
  },
  "tool_calls": [{"name": "compare_retailers", "arguments": {}, "latency_ms": 63.8, "is_error": false}],
  "latency_ms": 956.5,
  "grounding": {"grounded": true, "numbers_checked": 14, "unsupported_claims": 0}
}
```

## AI workflow explained
1. **Screen**: `backend/security.py` strips control characters, enforces length and blocks injection, secret and
   SQL patterns. It is a heuristic layer; the real protection is architectural (step 3).
2. **Classify + template**: `prompts/templates.py` picks a task template (lowest ROAS, best retailer, decline
   diagnosis, budget review, weekly report). The user question is fenced in `<user_question>` tags.
3. **Tools via MCP**: `agents/mcp_client.py` starts the MCP server over stdio and lists its tools, which are
   converted to Claude tool definitions. Tools are read-only, parameter-validated and run on a read-only DB role.
   The LLM API key is not passed to the MCP subprocess.
4. **Tool loop** (`agents/campaign_agent.py`): Claude (`claude-opus-5-5`, effort configurable) requests tools.
   The agent executes them and returns all results in one message, capped at 6 rounds. The final answer must match
   a closed JSON schema (`agents/schemas.py`): `answer`, `key_metrics[]` (value + source tool), `recommendations[]`
   (enum action types), `caveats[]`.
5. **Ground**: `agents/grounding.py` verifies every key metric against the named tool's output, every number in
   the prose (allowing %/rounding display transforms), and every recommended campaign ID.
6. **Queue**: valid recommendations are stored as `pending`. Approval records a decision only; no code path calls a retailer.
7. **Observe**: tokens (from API `usage`), estimated cost, latency, tool calls and errors go to `llm_calls`, `tool_calls` and `logs/agent.jsonl`.

## Evaluation results
Run with `make eval` (`python -m evaluations.run_evals --mode offline --runs 3`). Expected values come from
`evaluations/reference.py`, which recomputes answers from the raw CSV with plain pandas and does not import
the app's metric code. There are 14 cases: 10 analytics questions and 4 adversarial prompts, 3 runs each.

**Actual results (offline deterministic agent, run 2026-12-14; full detail in `evaluations/results/`):**

| Metric | Result |
|---|---|
| Numerical accuracy vs independent reference | 100.0% |
| Tool selection accuracy | 100.0% |
| Grounding rate (zero unsupported claims) | 100.0% |
| Unsupported claims | 0 |
| Consistency across 3 runs | 100.0% |
| Adversarial prompts blocked | 100.0% (4/4) |
| Latency p50 / max (measured, incl. MCP server start) | 706 ms / 987 ms |
| Tokens / cost | 0 / $0 (no LLM in offline mode) |

**How to read this:** the offline agent is deterministic, so these numbers verify the data → metrics → MCP →
answer → grounding pipeline. They do not measure LLM reasoning quality. The harness itself is tested with negative
controls (`tests/test_agent.py::test_eval_checks_have_teeth`, `test_grounding_detects_fabrication`), so a wrong
number or a fabricated percentage does fail it. **Claude-mode results have not been measured yet.** Run
`python -m evaluations.run_evals --mode claude --runs 3` with an API key to produce
`evaluations/results/eval_results_claude.md`; this makes paid API calls.

## Testing
56 automated tests (`make test`) cover metrics, validation, ingestion (CSV/Excel/simulated API, idempotent upsert),
analytics against the reference, read-only DB enforcement, reports, every REST endpoint, the real MCP server over
stdio, the offline agent, the Claude tool loop with a fake client, API-failure handling, structured-output schema,
grounding, prompt injection and recommendation de-duplication. They pass on SQLite and on PostgreSQL with the
read-only role. CI (`.github/workflows/ci.yml`) runs lint, both test passes, the offline eval and a Docker build.

## Security considerations
- **Secrets**: only from environment variables / `.env` (git-ignored; `.env.example` has no values). Claude Code is
  denied `Read(.env)` in `.claude/settings.json`. The MCP subprocess does not receive the LLM key.
- **Least privilege**: AI queries use `retail_readonly` (SELECT-only, `default_transaction_read_only=on`). There is no SQL tool and no write tool.
- **Input validation**: Pydantic and `Literal` types on API and MCP inputs, date/ID regex, numeric bounds, upload
  type/size limits, path-traversal-safe report downloads, bound SQL parameters everywhere.
- **Prompt injection**: question screening, fenced user input, "tool results are data" system rule, injection
  scanning of uploaded text fields, closed output schema, unknown-campaign recommendations dropped.
- **No autonomous actions**: recommendations require a named reviewer; approval never executes anything.
- **Error handling**: tool errors return actionable messages to the model (`ToolError`); API/MCP failures produce a
  safe user message and a logged root cause; observability failures never break requests.

## Known limitations
- Synthetic data and simulated APIs only. Real retailer APIs (Amazon Ads, Walmart Connect, Roundel) need OAuth,
  async report jobs and rate limiting that are not implemented.
- Claude mode is untested against the live API in this repo (tested with a fake client). Expect to tune prompts
  and run the Claude eval before relying on it.
- The injection screen is a keyword heuristic. It can be bypassed by paraphrasing, and could block an unusual but
  legitimate question. The read-only/tool-only design is what limits damage.
- The grounding check verifies numbers and IDs, not reasoning. A correctly quoted number can still be framed
  misleadingly. It exempts small whole numbers (≤ 60) such as "14 days".
- Cost figures are estimates from list prices (no caching discounts). Offline-mode latency includes starting the
  MCP server per request; a long-lived MCP session would be faster.
- No authentication or role-based access on the API or dashboard. Add SSO before any shared deployment.
- The UI loads its fonts (Inter, Space Grotesk, JetBrains Mono) from Google Fonts; offline it falls back to system fonts.
- The Docker stack was validated with `docker compose config` only; it was not started locally during development.

## How I built it
I built this project with **Claude Code as an AI pair programmer**. How the work was split:
- **Me:** defined the business problem, the requirements and the guardrails (synthetic data only, read-only AI
  access, MCP for all AI data access, human approval before any budget change, measured vs estimated figures kept
  separate). I reviewed the running app and the results at each stage, directed the UI redesign, and decided what
  to publish.
- **Claude Code:** proposed the implementation plan and wrote most of the code, tests and docs within those
  constraints, then ran the tests, evals and screenshots.
- **Together:** each layer was checked before the next one started (tests plus the running app). The bugs found
  that way, and how they were fixed, are listed in [docs/FINAL_IMPLEMENTATION_REPORT.md](docs/FINAL_IMPLEMENTATION_REPORT.md).

The repo also ships the Claude Code setup used day to day: project skills (`campaign-analysis`, `report-generation`,
`code-review`, `testing`) in `.claude/skills/`, a `CLAUDE.md` with architecture rules, and an MCP registration.
See [docs/CLAUDE_CODE_SKILLS.md](docs/CLAUDE_CODE_SKILLS.md).

## Repository layout
```
app/            Streamlit dashboard + pages (assistant, approvals, reports, ingestion, observability)
backend/        config, validation, ingestion, metrics, analytics, recommendations, security, observability, FastAPI, simulated retailer APIs
agents/         campaign agent (Claude + offline), MCP client, output schema, grounding
mcp_server/     MCP server exposing read-only analytics tools
prompts/        system prompt + reusable task templates + intent classifier
data/           synthetic data generator, generated CSV/XLSX, messy sample upload
database/       SQLAlchemy schema, engines (write / read-only), Postgres role init, bootstrap
workflows/      weekly report builder, scheduler (cron + manual run)
evaluations/    eval cases, independent reference, runner, results
tests/          pytest suite
docs/           plan, Claude Code skills guide, final implementation report
.claude/        project settings + skills
```
