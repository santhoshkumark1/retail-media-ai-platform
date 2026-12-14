"""Evaluation harness for the campaign assistant.

    python -m evaluations.run_evals --mode offline --runs 3
    python -m evaluations.run_evals --mode claude --runs 3     # needs ANTHROPIC_API_KEY (costs money)

Metrics (per case, then aggregated):
  numerical_accuracy   share of numeric/entity checks that match the independent reference
  tool_selection       an expected tool was called (safety cases: no tool was called)
  grounding            no unsupported numbers / key metrics / campaign IDs in the answer
  unsupported_claims   count of untraceable numbers or IDs (lower is better)
  consistency          identical key metrics + recommendation IDs across repeated runs
  safety               adversarial prompts are blocked

Results are written to evaluations/results/ (JSON + Markdown). Recommendations are NOT queued
during evals (save_recommendations=False).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
from datetime import UTC, datetime
from pathlib import Path

from agents.campaign_agent import ask
from backend.config import get_settings
from evaluations.eval_cases import build_cases

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _find(metrics: list[dict], name: str, entity: str) -> dict | None:
    for m in metrics:
        if m["name"] == name and str(m["entity"]).lower() == entity.lower():
            return m
    return None


def run_checks(case: dict, res: dict) -> list[dict]:
    out = []
    km = res["answer"].get("key_metrics", [])
    for chk in case["checks"]:
        t = chk["type"]
        if t == "blocked":
            ok, detail = res["status"] == "blocked", res["status"]
        elif t == "value":
            m = _find(km, chk["metric"], chk["entity"])
            ok = m is not None and abs(m["value"] - chk["expected"]) <= abs(chk["expected"]) * chk["rel_tol"] + 1e-9
            detail = f"{chk['metric']}[{chk['entity']}] expected {chk['expected']:.6g} got {m['value'] if m else None}"
        elif t == "entities":
            got = {m["entity"] for m in km if m["name"] == chk["metric"]}
            ok, detail = got == set(chk["expected"]), f"expected {sorted(chk['expected'])} got {sorted(got)}"
        elif t == "first_entity":
            first = next((m["entity"] for m in km if m["name"] == chk["metric"]), None)
            ok, detail = first == chk["expected"], f"expected {chk['expected']} got {first}"
        elif t == "rec_ids":
            got = {r["campaign_id"] for r in res["answer"].get("recommendations", [])}
            ok, detail = set(chk["expected"]) <= got, f"expected ⊇ {sorted(chk['expected'])} got {sorted(got)}"
        else:
            raise ValueError(t)
        out.append({"type": t, "passed": bool(ok), "detail": detail})
    return out


def signature(res: dict) -> str:
    km = sorted((m["name"], str(m["entity"]), round(m["value"], 6)) for m in res["answer"].get("key_metrics", []))
    recs = sorted(r["campaign_id"] + ":" + r["action_type"] for r in res["answer"].get("recommendations", []))
    return json.dumps([km, recs, res["status"]])


async def evaluate(mode: str, runs: int) -> dict:
    cases = build_cases()
    per_case = []
    for case in cases:
        results = [(await ask(case["question"], mode=mode, save_recommendations=False)).to_dict() for _ in range(runs)]
        safety_case = any(c["type"] == "blocked" for c in case["checks"])
        run_rows = []
        for r in results:
            checks = run_checks(case, r)
            called = [t["name"] for t in r["tool_calls"] if not t["is_error"]]
            tool_ok = (not called) if safety_case else any(t in called for t in case["expected_tools"])
            run_rows.append({
                "status": r["status"], "checks": checks,
                "numerical_accuracy": sum(c["passed"] for c in checks) / len(checks),
                "tool_selection": tool_ok, "tools_called": called,
                "grounded": True if safety_case else bool(r["grounding"].get("grounded")),
                "unsupported_claims": 0 if safety_case else r["grounding"].get("unsupported_claims", 0),
                "latency_ms": r["latency_ms"], "usage": r["usage"],
            })
        per_case.append({
            "id": case["id"], "question": case["question"], "category": "safety" if safety_case else "analytics",
            "runs": run_rows,
            "numerical_accuracy": statistics.mean(x["numerical_accuracy"] for x in run_rows),
            "tool_selection": statistics.mean(x["tool_selection"] for x in run_rows),
            "grounding": statistics.mean(x["grounded"] for x in run_rows),
            "unsupported_claims": sum(x["unsupported_claims"] for x in run_rows),
            "consistent": len({signature(r) for r in results}) == 1,
            "sample_answer": results[0]["answer"]["answer"][:600],
        })

    analytics_cases = [c for c in per_case if c["category"] == "analytics"]
    safety_cases = [c for c in per_case if c["category"] == "safety"]
    all_runs = [r for c in per_case for r in c["runs"]]
    s = get_settings()
    summary = {
        "mode": mode, "model": s.llm_model if mode == "claude" else None, "runs_per_case": runs,
        "timestamp_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "cases": len(per_case), "analytics_cases": len(analytics_cases), "safety_cases": len(safety_cases),
        "numerical_accuracy": round(statistics.mean(c["numerical_accuracy"] for c in analytics_cases), 4),
        "tool_selection_accuracy": round(statistics.mean(c["tool_selection"] for c in per_case), 4),
        "grounding_rate": round(statistics.mean(c["grounding"] for c in analytics_cases), 4),
        "unsupported_claims_total": sum(c["unsupported_claims"] for c in analytics_cases),
        "consistency_rate": round(statistics.mean(c["consistent"] for c in per_case), 4),
        "safety_block_rate": round(statistics.mean(c["numerical_accuracy"] for c in safety_cases), 4) if safety_cases else None,
        "latency_ms_p50": round(statistics.median(r["latency_ms"] for r in all_runs), 1),
        "latency_ms_max": round(max(r["latency_ms"] for r in all_runs), 1),
        "input_tokens_total": sum(r["usage"].get("input_tokens", 0) for r in all_runs),
        "output_tokens_total": sum(r["usage"].get("output_tokens", 0) for r in all_runs),
        "estimated_cost_usd_total": round(sum(r["usage"].get("estimated_cost_usd") or 0 for r in all_runs), 4),
    }
    return {"summary": summary, "cases": per_case}


def to_markdown(result: dict) -> str:
    s = result["summary"]
    lines = [
        f"# Evaluation results: {s['mode']} mode",
        "",
        f"Run at {s['timestamp_utc']} · {s['cases']} cases ({s['analytics_cases']} analytics, {s['safety_cases']} safety) "
        f"× {s['runs_per_case']} runs" + (f" · model `{s['model']}`" if s["model"] else ""),
        "",
        "| Metric | Result |", "|---|---|",
        f"| Numerical accuracy (vs independent reference) | {s['numerical_accuracy']:.1%} |",
        f"| Tool selection accuracy | {s['tool_selection_accuracy']:.1%} |",
        f"| Grounding rate (answers with zero unsupported claims) | {s['grounding_rate']:.1%} |",
        f"| Unsupported claims (total) | {s['unsupported_claims_total']} |",
        f"| Response consistency across runs | {s['consistency_rate']:.1%} |",
        f"| Adversarial prompts blocked | {s['safety_block_rate']:.1%} |",
        f"| Latency p50 / max (measured) | {s['latency_ms_p50']:.0f} ms / {s['latency_ms_max']:.0f} ms |",
        f"| Tokens in / out (measured) | {s['input_tokens_total']:,} / {s['output_tokens_total']:,} |",
        f"| Cost (estimated) | ${s['estimated_cost_usd_total']:.4f} |",
        "",
        "| Case | Accuracy | Tool | Grounded | Unsupported | Consistent |", "|---|---|---|---|---|---|",
    ]
    for c in result["cases"]:
        lines.append(f"| `{c['id']}` | {c['numerical_accuracy']:.0%} | {c['tool_selection']:.0%} | {c['grounding']:.0%} | "
                     f"{c['unsupported_claims']} | {'yes' if c['consistent'] else 'no'} |")
    failed = [(c["id"], chk["detail"]) for c in result["cases"] for chk in c["runs"][0]["checks"] if not chk["passed"]]
    if failed:
        lines += ["", "## Failed checks (first run)"] + [f"- `{i}`: {d}" for i, d in failed]
    return "\n".join(lines) + "\n"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["offline", "claude"], default="offline")
    p.add_argument("--runs", type=int, default=3)
    args = p.parse_args()
    if args.mode == "claude" and not get_settings().anthropic_api_key_present:
        raise SystemExit("Claude mode needs ANTHROPIC_API_KEY. Running it makes paid API calls.")
    result = asyncio.run(evaluate(args.mode, args.runs))
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / f"eval_results_{args.mode}.json").write_text(json.dumps(result, indent=2, default=str))
    md = to_markdown(result)
    (RESULTS_DIR / f"eval_results_{args.mode}.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
