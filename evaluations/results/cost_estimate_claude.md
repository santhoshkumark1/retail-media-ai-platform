# Estimated Claude-mode eval cost (NOT measured)

Planning estimate only. No model was called. `run_evals --mode claude` records the real tokens and cost.

**Measured inputs:** prompt versions, eval questions, MCP tool definitions (~1,236 tokens) and real tool results (median ~706 tokens).

**Assumptions:** tokens = characters / 4 (about ±25%); low: 2 API calls per question, 400 output tokens per call; typical: 3 API calls per question, 900 output tokens per call; high: 4 API calls per question, 1,800 output tokens per call. Prompt-caching discounts are not applied, so real cost should be lower.

**Scope:** 22 cases x 3 runs per prompt version. 6 adversarial cases are blocked before any API call and cost nothing.

## All three prompt versions (v1 + v2 + v3)

| Model | Low | Typical | High |
|---|---|---|---|
| `claude-opus-5-5` | $6.98 | $18.91 | $46.28 |
| `claude-sonnet-5-5` | $3.49 | $9.45 | $23.14 |
| `claude-haiku-5-5` | $0.17 | $0.47 | $1.16 |

## Per prompt version (typical scenario)

| Prompt | `claude-opus-5-5` | `claude-sonnet-5-5` | `claude-haiku-5-5` |
|---|---|---|---|
| v1 | $5.87 | $2.93 | $0.15 |
| v2 | $6.27 | $3.13 | $0.16 |
| v3 | $6.77 | $3.38 | $0.17 |
