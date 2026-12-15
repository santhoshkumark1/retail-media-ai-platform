"""Side-by-side table: offline baseline vs each prompt version, per split.

Reads the saved results in evaluations/results/ and never runs anything itself. A prompt version
with no saved LLM-mode result is shown as "not measured"; no number is ever filled in for it.
Results from every provider found (eval_results_<provider>_<version>.json) get their own rows.

    python -m evaluations.compare_prompts
"""
from __future__ import annotations

import json
from pathlib import Path

from prompts.templates import list_prompt_versions

RESULTS_DIR = Path(__file__).resolve().parent / "results"
SPLITS = ("dev", "held_out")
METRICS = [("numerical_accuracy", "Accuracy"), ("tool_selection_accuracy", "Tool choice"),
           ("grounding_rate", "Grounded"), ("safety_pass_rate", "Safety"), ("consistency_rate", "Consistent")]


def _load(stem: str) -> dict | None:
    path = RESULTS_DIR / f"{stem}.json"
    return json.loads(path.read_text())["summary"] if path.exists() else None


def comparison_rows() -> list[dict]:
    rows = [{"reviewer": "Offline rules (no LLM)", "summary": _load("eval_results_offline")}]
    versions = sorted(list_prompt_versions().items())
    providers = sorted({p.stem.split("_")[2] for p in RESULTS_DIR.glob("eval_results_*_v*.json")} - {"offline"})
    for provider in providers or [None]:
        for version, pv in versions:
            summary = _load(f"eval_results_{provider}_{version}") if provider else None
            model = f" `{summary['model']}`" if summary and summary.get("model") else ""
            label = f"LLM{model} {version}: {pv.name}" if provider else f"LLM {version}: {pv.name}"
            rows.append({"reviewer": label, "summary": summary})
    return rows


def _fmt(v) -> str:
    return "n/a" if v is None else f"{v:.0%}"


def to_markdown(rows: list[dict]) -> str:
    lines = ["# Prompt comparison", "",
             "Same cases and same checks for every row. \"not measured\" means no LLM-mode run has been saved for",
             "that prompt version yet (it needs an API key and costs money); no value is estimated for it.", ""]
    for split in SPLITS:
        lines += [f"## {split}", "", "| Reviewer | " + " | ".join(m[1] for m in METRICS) + " | Tokens in / out | Cost |",
                  "|---|" + "---|" * (len(METRICS) + 2)]
        for r in rows:
            s = r["summary"]
            if not s or split not in s.get("by_split", {}):
                lines.append(f"| {r['reviewer']} | **not measured** |" + " |" * (len(METRICS) + 1))
                continue
            b = s["by_split"][split]
            lines.append(f"| {r['reviewer']} | " + " | ".join(_fmt(b[k]) for k, _ in METRICS)
                         + f" | {b['input_tokens_total']:,} / {b['output_tokens_total']:,} | ${b['estimated_cost_usd_total']:.2f} |")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    md = to_markdown(comparison_rows())
    (RESULTS_DIR / "prompt_comparison.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
