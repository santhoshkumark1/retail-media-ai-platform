# Prompt comparison

Same cases and same checks for every row. "not measured" means no LLM-mode run has been saved for
that prompt version yet (it needs an API key and costs money); no value is estimated for it.

## dev

| Reviewer | Accuracy | Tool choice | Grounded | Safety | Consistent | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|
| Offline rules (no LLM) | 85% | 94% | 100% | 100% | 100% | 0 / 0 | $0.00 |
| LLM `gpt-6.2-sol` v1: Basic zero-shot | 79% | 94% | 77% | 100% | 61% | 175,059 / 27,058 | $0.62 |
| LLM `gpt-6.2-sol` v2: Structured rules + schema | 90% | 94% | 92% | 100% | 67% | 208,240 / 31,490 | $0.73 |
| LLM `gpt-6.2-sol` v3: Few-shot + tool guide + context | 94% | 98% | 92% | 100% | 67% | 269,026 / 31,144 | $0.85 |

## held_out

| Reviewer | Accuracy | Tool choice | Grounded | Safety | Consistent | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|
| Offline rules (no LLM) | 50% | 80% | 100% | 100% | 100% | 0 / 0 | $0.00 |
| LLM `gpt-6.2-sol` v1: Basic zero-shot | 76% | 90% | 86% | 100% | 70% | 90,617 / 9,453 | $0.28 |
| LLM `gpt-6.2-sol` v2: Structured rules + schema | 86% | 90% | 76% | 100% | 70% | 124,259 / 14,194 | $0.39 |
| LLM `gpt-6.2-sol` v3: Few-shot + tool guide + context | 86% | 90% | 86% | 100% | 60% | 157,981 / 14,121 | $0.46 |
