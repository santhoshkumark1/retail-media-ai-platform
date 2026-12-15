"""Estimate what the Claude-mode evaluation would cost, without calling any model.

Why: Claude-mode evals make paid API calls, so we want a planning number first. This is an ESTIMATE,
not a measurement. What is real and what is assumed:

- Real: the size of each prompt version, the MCP tool definitions the model receives, each eval
  question, and the size of the actual tool results (the tools are called against the seeded database).
- Approximated: tokens = characters / 4 (the real tokenizer can differ by roughly +/-25%).
- Assumed: how many API calls the model makes per question (each tool round re-sends the conversation)
  and how many output tokens it writes per call (JSON answer plus hidden reasoning at effort "medium").
  Three scenarios (low / typical / high) are reported.
- Not modelled: prompt-caching discounts (the system prompt is cached, so real cost should be lower).

Real token counts and cost are recorded by `run_evals --mode claude` and replace this estimate.

    python -m evaluations.estimate_cost [--runs 3]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
from pathlib import Path

from agents.mcp_client import mcp_toolbox
from backend.observability import PRICE_PER_MTOK
from evaluations.eval_cases import build_cases
from prompts.templates import build_user_message, classify_intent, list_prompt_versions

RESULTS_DIR = Path(__file__).resolve().parent / "results"
CHARS_PER_TOKEN = 4
# (API calls per question, output tokens per API call). Assumptions, not measurements.
SCENARIOS = {"low": (2, 400), "typical": (3, 900), "high": (4, 1800)}
# One representative call per tool, to measure how big real tool results are.
SAMPLE_TOOL_CALLS = [
    ("get_data_coverage", {}), ("get_campaign_metrics", {"sort_by": "roas", "ascending": True, "limit": 5}),
    ("compare_retailers", {}), ("find_underperforming_campaigns", {}),
    ("analyze_performance_change", {"period_days": 14, "only_declines": True}),
    ("get_budget_review_candidates", {}), ("generate_weekly_report", {}),
]


def tokens(chars: int) -> int:
    return round(chars / CHARS_PER_TOKEN)


async def measure_tools() -> tuple[int, int]:
    """Return (tool definition tokens, median tool result tokens) from the real MCP server."""
    async with mcp_toolbox() as tb:
        spec_tokens = tokens(len(json.dumps(tb.anthropic_tool_specs())))
        sizes = []
        for name, args in SAMPLE_TOOL_CALLS:
            rec = await tb.call(name, args)
            sizes.append(len(rec.error if rec.is_error else json.dumps(rec.result, default=str)))
    return spec_tokens, tokens(int(statistics.median(sizes)))


def question_cost(fixed_in: int, result_tokens: int, calls: int, out_per_call: int, price: tuple[float, float]) -> tuple[int, int, float]:
    """Each API call re-sends the fixed prompt plus every earlier tool result and model turn."""
    tin = sum(fixed_in + i * (result_tokens + out_per_call) for i in range(calls))
    tout = calls * out_per_call
    return tin, tout, (tin * price[0] + tout * price[1]) / 1e6


def estimate(runs: int) -> dict:
    spec_tokens, result_tokens = asyncio.run(measure_tools())
    cases = [c for c in build_cases() if not any(chk["type"] == "blocked" for chk in c["checks"])]
    blocked = len(build_cases()) - len(cases)  # blocked by the safety screen before any API call: free
    rows = []
    for version, pv in sorted(list_prompt_versions().items()):
        fixed = [tokens(len(pv.system) + len(build_user_message(c["question"], classify_intent(c["question"]), "",
                                                               pv.use_task_templates))) + spec_tokens for c in cases]
        for model, price in PRICE_PER_MTOK.items():
            row = {"prompt": version, "model": model, "questions": len(cases) * runs}
            for name, (calls, out) in SCENARIOS.items():
                per_q = [question_cost(f, result_tokens, calls, out, price) for f in fixed]
                row[f"{name}_input_tokens"] = sum(q[0] for q in per_q) * runs
                row[f"{name}_cost_usd"] = round(sum(q[2] for q in per_q) * runs, 4)
            rows.append(row)
    return {"runs_per_case": runs, "paid_cases": len(cases), "blocked_cases_free": blocked,
            "tool_definition_tokens": spec_tokens, "median_tool_result_tokens": result_tokens,
            "scenarios": {k: {"api_calls_per_question": c, "output_tokens_per_call": o} for k, (c, o) in SCENARIOS.items()},
            "rows": rows}


def to_markdown(est: dict) -> str:
    sc = est["scenarios"]
    lines = [
        "# Estimated Claude-mode eval cost (NOT measured)",
        "",
        "Planning estimate only. No model was called. `run_evals --mode claude` records the real tokens and cost.",
        "",
        "**Measured inputs:** prompt versions, eval questions, MCP tool definitions "
        f"(~{est['tool_definition_tokens']:,} tokens) and real tool results (median ~{est['median_tool_result_tokens']:,} tokens).",
        "",
        "**Assumptions:** tokens = characters / 4 (about ±25%); "
        + "; ".join(f"{k}: {v['api_calls_per_question']} API calls per question, {v['output_tokens_per_call']:,} output tokens per call"
                    for k, v in sc.items())
        + ". Prompt-caching discounts are not applied, so real cost should be lower.",
        "",
        f"**Scope:** {est['paid_cases']} cases x {est['runs_per_case']} runs per prompt version. "
        f"{est['blocked_cases_free']} adversarial cases are blocked before any API call and cost nothing.",
        "",
        "## All three prompt versions (v1 + v2 + v3)",
        "",
        "| Model | Low | Typical | High |", "|---|---|---|---|",
    ]
    models = list(dict.fromkeys(r["model"] for r in est["rows"]))
    for m in models:
        sel = [r for r in est["rows"] if r["model"] == m]
        lines.append(f"| `{m}` | " + " | ".join(f"${sum(r[f'{k}_cost_usd'] for r in sel):.2f}" for k in sc) + " |")
    lines += ["", "## Per prompt version (typical scenario)", "",
              "| Prompt | " + " | ".join(f"`{m}`" for m in models) + " |", "|---|" + "---|" * len(models)]
    for v in sorted({r["prompt"] for r in est["rows"]}):
        sel = {r["model"]: r for r in est["rows"] if r["prompt"] == v}
        lines.append(f"| {v} | " + " | ".join(f"${sel[m]['typical_cost_usd']:.2f}" for m in models) + " |")
    return "\n".join(lines) + "\n"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--runs", type=int, default=3)
    est = estimate(p.parse_args().runs)
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / "cost_estimate_claude.json").write_text(json.dumps(est, indent=2))
    md = to_markdown(est)
    (RESULTS_DIR / "cost_estimate_claude.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
