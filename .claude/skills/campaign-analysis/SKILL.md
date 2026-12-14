---
name: campaign-analysis
description: Analyze retail media campaign performance (ROAS, CTR, CPC, conversion rate, ACoS, profit) for Amazon, Walmart and Target using the project's read-only MCP analytics tools. Use when asked how campaigns, retailers or products are performing, why performance changed, or which campaigns need budget review.
---

# Campaign analysis

Answer business questions about campaign performance with numbers that come from the
`retail-media-analytics` MCP server (registered in `.mcp.json`). Never compute metrics by hand
from the CSV and never invent figures.

## Steps
1. Call `get_data_coverage` to learn the date range. Interpret "last week" relative to the data's
   `end_date`, not today's date.
2. Pick the tool that matches the question:
   | Question | Tool |
   |---|---|
   | best / worst campaigns, a specific campaign | `get_campaign_metrics` (sort_by, ascending, retailer, campaign_id) |
   | retailer comparison | `compare_retailers` |
   | below-target campaigns | `find_underperforming_campaigns` |
   | why did X change | `analyze_performance_change` (`only_declines=true` for a scan) |
   | what should we review | `get_budget_review_candidates` |
3. Report in this shape:
   - **Answer**: one or two sentences.
   - **Evidence**: a small table of the metrics used (ROAS 2 decimals, % to 1 decimal, $ whole dollars).
   - **Drivers** (for changes): name the primary driver from the decomposition
     (Revenue = Impressions × CTR × CVR × AOV; ROAS = CVR × AOV / CPC).
   - **Caveats**: synthetic data; profit only where cost data exists (`profit_coverage_pct`).
4. Recommendations are suggestions for human review. Say explicitly that nothing was changed.

## Metric conventions
`ctr`, `cvr`, `acos`, `*_change_pct` are fractions (0.052 = 5.2%). `roas` is a multiple. Aggregates
are ratio-of-sums. Definitions: `backend/metrics.py`.
