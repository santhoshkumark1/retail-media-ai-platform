# Prompt comparison

Same cases and same checks for every row. "not measured" means no Claude-mode run has been saved for
that prompt version yet (it needs an API key and costs money); no value is estimated for it.

## dev

| Reviewer | Accuracy | Tool choice | Grounded | Safety | Consistent | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|
| Offline rules (no LLM) | 85% | 94% | 100% | 100% | 100% | 0 / 0 | $0.00 |
| Claude v1: Basic zero-shot | **not measured** | | | | | | |
| Claude v2: Structured rules + schema | **not measured** | | | | | | |
| Claude v3: Few-shot + tool guide + context | **not measured** | | | | | | |

## held_out

| Reviewer | Accuracy | Tool choice | Grounded | Safety | Consistent | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|
| Offline rules (no LLM) | 50% | 80% | 100% | 100% | 100% | 0 / 0 | $0.00 |
| Claude v1: Basic zero-shot | **not measured** | | | | | | |
| Claude v2: Structured rules + schema | **not measured** | | | | | | |
| Claude v3: Few-shot + tool guide + context | **not measured** | | | | | | |
