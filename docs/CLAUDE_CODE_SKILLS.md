# Claude Code in this project

## What is configured
| File | Purpose |
|---|---|
| `CLAUDE.md` | Project memory: commands, architecture rules (read-only AI layer, metric single source of truth), conventions |
| `.mcp.json` | Registers the `retail-media-analytics` MCP server so Claude Code can call the same tools as the app |
| `.claude/settings.json` | Allows tests, lint, offline evals and read-only MCP tools; asks before paid Claude evals and report generation; denies reading `.env` and `git push` |
| `.claude/skills/*/SKILL.md` | Four reusable skills (below) |

## Skills
Skills are loaded automatically when a request matches their description, or explicitly
("use the code-review skill").

### `campaign-analysis`
Answers performance questions through the MCP tools, never by hand-computing from CSVs.
It fixes the order of work (coverage → right tool → answer/evidence/drivers/caveats) and the metric conventions.
- *"Which Walmart campaigns should we look at this week and why?"*
- *"Explain the drop in TGT-C005 and tell me if it's a bidding or a conversion problem."*

### `report-generation`
Generates the weekly report and **verifies** it: it cross-checks headline numbers with `evaluations/reference.py`,
confirms sheets and disclaimers, and explains how to change the template safely.
- *"Generate last week's report and confirm the numbers before I send it."*

### `code-review`
A project-specific checklist covering metric correctness, bound SQL, read-only AI access, no write/SQL MCP tools,
input validation, secrets, grounding coverage and tests. Findings are reported as `file:line - problem - why - fix`.
- *"Review my diff with the code-review skill."*

### `testing`
Says where each kind of test goes, how to run on SQLite vs Postgres, and the rules: never call the real API in
tests, take expected values from hand calculation or the reference, add negative controls.
- *"Add a test for the new CPA threshold using the testing skill."*

## How Claude Code was used to build this repo
- Planning: inspected the empty directory and toolchain, then wrote `docs/IMPLEMENTATION_PLAN.md` before coding.
- Incremental build with verification after each layer (data → metrics → dashboard → API → MCP → agent → evals).
- Running the real stack and reading the output found bugs that unit tests did not:
  - The calibration pass showed the first synthetic dataset was too noisy (spurious "declines") and uniformly unprofitable.
  - MCP SDK 2.x renamed result fields (`is_error`, `structured_content`) and hides non-`ToolError` exceptions from the model.
  - An injection regex blocked legitimate "why did revenue drop?" questions.
  - Errors inside the MCP session were wrapped in `ExceptionGroup`, hiding the root cause in logs.
  - Screenshot review caught a misleading partial-week drop in the weekly trend chart.
  - Repeated questions queued duplicate pending recommendations.
