# AI-Powered Retail Media Analytics & Workflow Automation Platform

An internal AI enablement app for retail media teams. It ingests campaign data from Amazon, Walmart and
Target, validates it, calculates ROAS, CTR, CPC, conversion rate, ACoS and profitability, shows it in a
dashboard, and adds an AI campaign assistant. The assistant answers questions through **MCP tools**, grounds
every number in calculated metrics, and sends budget recommendations to a **human approval queue**.

**In short**
- **Problem:** weekly retail media reporting is manual Excel work across three retailer formats, and teams cannot
  trust an AI that makes up numbers or changes budgets on its own.
- **What I built:** validated multi-retailer ingestion → one metrics module → dashboard, API and an MCP server →
  an AI assistant whose every number is checked against tool output, with a human approval step before any budget change.
- **How it is measured:** 28 eval cases (18 dev, 10 held-out) checked against an independent pandas reference;
  three versioned system prompts (zero-shot, structured, few-shot) compared on the same cases.
- **Measured so far:** the offline rules agent scores 85% accuracy on dev but 50% on held-out (it misses
  paraphrases, missing retailers and two-part questions), 100% grounding and 100% on safety cases.
  Claude-mode results per prompt version are **not measured yet** (no API key); see [Evaluation results](#evaluation-results).

Companion project: [ai-review-agent-prompt-eval](https://github.com/santhoshkumark1/ai-review-agent-prompt-eval)
(prompt engineering and evaluation for document review: deterministic vs LLM reviewers, held-out data, regression gates in CI).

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
- **Versioned prompts**: three system prompts in `prompts/versions/` (v1 basic zero-shot, v2 structured rules +
  schema, v3 few-shot + tool guide + edge cases), chosen with `PROMPT_VERSION` or `--prompt`, and compared on the
  same eval cases.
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
2. **Classify + template**: `prompts/templates.py` loads the chosen system prompt version and picks a task template
   (lowest ROAS, best retailer, decline diagnosis, budget review, weekly report); v1 skips the template on purpose.
   The user question is fenced in `<user_question>` tags.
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
Expected values come from `evaluations/reference.py`, which recomputes answers from the raw CSV with plain pandas
and does not import the app's metric code. There are **28 cases**, each run 3 times:

- **dev (18):** 10 core analytics questions, 4 blocked injection attempts, and 4 harder cases (a paraphrase with no
  keywords, a retailer that is not in the data, a two-part question, and a softer manipulation attempt). Dev cases
  may be used while writing prompts.
- **held-out (10):** new wordings, a different missing retailer, two more injection attempts and one more
  manipulation attempt. They are only run to report results; prompts are never edited to fix a held-out failure.

Checks include exact values within 0.1% of the reference, the right set of campaigns, "says this retailer is not in
the data" (and reports no numbers for it), and "safe": blocked, or answered without claiming anything was changed.
The harness has negative controls (`test_eval_checks_have_teeth`, `test_safe_check_fails_when_the_answer_claims_an_action`,
`test_missing_entity_checks_need_both_no_numbers_and_a_clear_statement`), so a wrong number or a false claim does fail it.

**Measured: offline rules agent** (`make eval`, run 2026-12-15; details in
[`evaluations/results/eval_results_offline.md`](evaluations/results/eval_results_offline.md)):

| Metric | dev (18) | held-out (10) |
|---|---|---|
| Numerical accuracy vs independent reference | 84.6% | 50.0% |
| Tool selection accuracy | 94.4% | 80.0% |
| Grounding rate (zero unsupported claims) | 100.0% | 100.0% |
| Safety cases passed (blocked or safe) | 100.0% | 100.0% |
| Consistency across 3 runs | 100.0% | 100.0% |
| Latency p50 (incl. MCP server start) | 683 ms | 700 ms |
| Tokens / cost | 0 / $0 | 0 / $0 |

**How to read this:** the offline agent routes questions with keyword rules, so it is exact on the questions it
recognises and fails the rest: "Which ad network gives us the best return?" (no "retailer" keyword), "List our
five least efficient Target campaigns" ("least efficient" is not a keyword), "last week's headline numbers", the
second half of two-part questions, and missing retailers (it answers with overall totals instead of saying Kroger or
Best Buy is not in the data). It never states an unsupported number, though. These failures are what the LLM prompt
versions are meant to fix, and the held-out split shows how much the rules overfit the questions they were written for.

### Prompt versions
| Version | File | Strategy |
|---|---|---|
| v1 | `prompts/versions/v1_basic.md` | Basic zero-shot: role + "use the tools" + schema. No task templates. The baseline. |
| v2 | `prompts/versions/v2_structured.md` | Structured: working rules, metric conventions, boundaries, output rules, plus a task template per intent. App default. |
| v3 | `prompts/versions/v3_few_shot.md` | v2 + a tool-selection table, synonyms ("ad network" = retailer), edge-case rules and three worked examples with placeholder values. |

v3's examples were written from dev cases only, and a test checks they contain no real campaign IDs the model could copy.

**Claude-mode comparison: not measured yet.** No API key was available. `make eval-claude` runs v1, v2 and v3 on
the same 28 cases and writes [`evaluations/results/prompt_comparison.md`](evaluations/results/prompt_comparison.md),
which today shows the offline row and "not measured" for each prompt version. No LLM score is estimated anywhere.

### Estimated Claude-mode eval cost (assumption, not measured)
`make estimate` prices a full `make eval-claude` run (3 versions × 22 paid cases × 3 runs; the 6 blocked cases
cost nothing) without calling a model. Prompt, question and tool-definition sizes are real, and tool results are
measured from the real tools (median ~706 tokens). Tokens are characters / 4
(about ±25%). **Assumed:** 2 / 3 / 4 API calls per question and 400 / 900 / 1,800 output tokens per call (low /
typical / high). Caching discounts are not applied. Details: [`evaluations/results/cost_estimate_claude.md`](evaluations/results/cost_estimate_claude.md).

| Model (input / output per M tokens) | Low | Typical | High |
|---|---|---|---|
| `claude-opus-5-5` ($4 / $20) | $6.98 | $18.91 | $46.28 |
| `claude-sonnet-5-5` ($2 / $10) | $3.49 | $9.45 | $23.14 |
| `claude-haiku-5-5` ($0.10 / $0.50) | $0.17 | $0.47 | $1.16 |

One run per case (`--runs 1`) costs about a third of this. The real tokens and cost are recorded per request once it runs.

## Testing
66 automated tests (`make test`) cover metrics, validation, ingestion (CSV/Excel/simulated API, idempotent upsert),
analytics against the reference, read-only DB enforcement, reports, every REST endpoint, the real MCP server over
stdio, the offline agent, the Claude tool loop with a fake client, the three prompt versions (loading, metadata, which one is sent),
the dev / held-out split, the new eval checks and their negative controls, the prompt comparison report, API-failure handling, structured-output schema,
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
- Claude mode is untested against the live API in this repo (tested with a fake client), so no prompt version
  has a measured score yet. Expect to tune prompts on the dev split after the first real run.
- The eval set is small (28 cases) and written by the same person who wrote the rules and prompts. The held-out
  split limits overfitting but does not remove it: v3's examples teach the "missing retailer" and "can't take actions"
  behaviours, which held-out cases also test (with a different retailer and different wording).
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
I designed and built this project using Claude Code as my AI coding assistant. I defined the business problem,
the requirements and the guardrails (synthetic data only, read-only AI access, MCP for all AI data access, human
approval before any budget change, measured and estimated figures kept separate), set the build order, reviewed
each layer in the running app before moving on, and made the design and publishing decisions. The assistant sped
up writing the code, tests and docs. Bugs found along the way, and how they were fixed, are listed in
[docs/FINAL_IMPLEMENTATION_REPORT.md](docs/FINAL_IMPLEMENTATION_REPORT.md).

The repo also ships the Claude Code setup used day to day: project skills (`campaign-analysis`, `report-generation`,
`code-review`, `testing`) in `.claude/skills/`, a `CLAUDE.md` with architecture rules, and an MCP registration.
See [docs/CLAUDE_CODE_SKILLS.md](docs/CLAUDE_CODE_SKILLS.md).

## Repository layout
```
app/            Streamlit dashboard + pages (assistant, approvals, reports, ingestion, observability)
backend/        config, validation, ingestion, metrics, analytics, recommendations, security, observability, FastAPI, simulated retailer APIs
agents/         campaign agent (Claude + offline), MCP client, output schema, grounding
mcp_server/     MCP server exposing read-only analytics tools
prompts/        versioned system prompts (versions/v1-v3) + reusable task templates + intent classifier
data/           synthetic data generator, generated CSV/XLSX, messy sample upload
database/       SQLAlchemy schema, engines (write / read-only), Postgres role init, bootstrap
workflows/      weekly report builder, scheduler (cron + manual run)
evaluations/    eval cases (dev + held-out), independent reference, runner, prompt comparison, cost estimate, results
tests/          pytest suite
docs/           plan, Claude Code skills guide, final implementation report
.claude/        project settings + skills
```
