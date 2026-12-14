"""Weekly campaign performance report: Excel workbook + executive summary (Markdown).

The executive summary is assembled from calculated metrics with a fixed template, so
every number in it is traceable. (The AI assistant can narrate a report, but the
report file itself never depends on an LLM.)

    python -m workflows.reporting                 # report for the latest complete week in the data
    python -m workflows.reporting --week-end 2026-11-29
"""
from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import insert
from sqlalchemy.engine import Engine

from backend import analytics
from backend.analytics import Filters
from backend.config import PROJECT_ROOT, get_settings
from backend.recommendations import budget_review_candidates
from database import db

KPIS = ["ad_spend", "attributed_revenue", "roas", "acos", "ctr", "cpc", "cvr", "conversions", "campaign_profit"]


def _wow(cur: dict, prev: dict) -> dict:
    out = {}
    for k in KPIS:
        a, b = cur.get(k), prev.get(k)
        out[k] = None if a is None or not b else round((a - b) / abs(b), 4)
    return out


def default_week_end(engine: Engine | None = None) -> date:
    """Latest Sunday on or before the last date in the data (complete Mon-Sun week)."""
    last = pd.to_datetime(analytics.data_coverage(engine)["end_date"]).date()
    return last - timedelta(days=(last.weekday() + 1) % 7)


def build_weekly_report(week_end: date | None = None, engine: Engine | None = None, settings=None) -> dict:
    settings = settings or get_settings()
    week_end = week_end or default_week_end(engine)
    week_start = week_end - timedelta(days=6)
    prev_end, prev_start = week_start - timedelta(days=1), week_start - timedelta(days=7)
    cur_f, prev_f = Filters(start_date=week_start, end_date=week_end), Filters(start_date=prev_start, end_date=prev_end)

    cur, prev = analytics.kpi_summary(cur_f, engine), analytics.kpi_summary(prev_f, engine)
    if not cur:
        raise ValueError(f"No data for week {week_start} to {week_end}")
    retailers = analytics.retailer_comparison(cur_f, engine)
    campaigns = analytics.campaign_metrics(cur_f, engine=engine)
    under = analytics.underperforming_campaigns(settings.roas_threshold, settings.min_spend_for_review / 4, cur_f, engine)
    declines = analytics.declining_campaigns(7, end_date=week_end, engine=engine)
    candidates = budget_review_candidates(settings.roas_threshold, settings.min_spend_for_review / 4, 7, cur_f, engine)
    wow = _wow(cur, prev)
    best = retailers.iloc[0]

    summary = {
        "report": "Weekly Retail Media Performance (SYNTHETIC DATA)",
        "week_start": str(week_start), "week_end": str(week_end),
        "kpis_current": {k: cur.get(k) for k in KPIS}, "kpis_previous": {k: prev.get(k) for k in KPIS},
        "week_over_week_change": wow,
        "best_retailer_by_roas": {"retailer": best["retailer"], "roas": float(best["roas"])},
        "underperforming_campaigns": analytics.df_records(under[["campaign_id", "retailer", "roas", "ad_spend"]], 4),
        "declining_campaigns": [{k: r[k] for k in ["campaign_id", "retailer", "roas_change_pct", "revenue_change_pct",
                                                    "primary_roas_driver"]} for r in declines["rows"]],
        "recommendations_pending_review": len(candidates),
    }
    summary["executive_summary_md"] = executive_summary_md(summary)

    out_dir = settings.reports_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"weekly_report_{week_end.isoformat()}"
    xlsx = out_dir / f"{stem}.xlsx"
    write_excel(xlsx, summary, retailers, campaigns, under, pd.DataFrame(declines["rows"]), pd.DataFrame(candidates))
    md = out_dir / f"{stem}_executive_summary.md"
    md.write_text(summary["executive_summary_md"], encoding="utf-8")
    summary["files"] = {"excel": _rel(xlsx), "executive_summary": _rel(md)}
    return summary


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def _usd(v: float) -> str:
    return f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}"


def _fmt_pct(v) -> str:
    return "n/a" if v is None else f"{v * 100:+.1f}%"


def executive_summary_md(s: dict) -> str:
    c, w = s["kpis_current"], s["week_over_week_change"]
    lines = [
        f"# Weekly Retail Media Summary: {s['week_start']} to {s['week_end']}",
        "",
        "_Synthetic demo data. Figures are calculated from the analytics database; no figures are model-generated._",
        "",
        "## Headline",
        f"- Ad spend **${c['ad_spend']:,.0f}** ({_fmt_pct(w['ad_spend'])} WoW), attributed revenue "
        f"**${c['attributed_revenue']:,.0f}** ({_fmt_pct(w['attributed_revenue'])} WoW).",
        f"- ROAS **{c['roas']:.2f}x** ({_fmt_pct(w['roas'])} WoW); ACoS {c['acos'] * 100:.1f}%; "
        f"CTR {c['ctr'] * 100:.2f}%; CPC ${c['cpc']:.2f}; conversion rate {c['cvr'] * 100:.2f}%.",
        f"- Best retailer by ROAS: **{s['best_retailer_by_roas']['retailer']}** "
        f"({s['best_retailer_by_roas']['roas']:.2f}x).",
    ]
    if c.get("campaign_profit") is not None:
        lines.append(f"- Campaign profit (where cost data exists): {_usd(c['campaign_profit'])}.")
    lines += ["", "## Needs attention"]
    if s["underperforming_campaigns"]:
        worst = ", ".join(f"{u['campaign_id']} ({u['roas']:.2f}x)" for u in s["underperforming_campaigns"][:5])
        lines.append(f"- {len(s['underperforming_campaigns'])} campaigns below the ROAS target. Lowest: {worst}.")
    if s["declining_campaigns"]:
        dec = ", ".join(f"{d['campaign_id']} (ROAS {_fmt_pct(d['roas_change_pct'])}, driver {d['primary_roas_driver'].upper()})"
                        for d in s["declining_campaigns"][:5])
        lines.append(f"- Week-over-week declines: {dec}.")
    lines += ["", "## Next steps",
              f"- {s['recommendations_pending_review']} budget-review recommendations are waiting for human approval. "
              "No budget changes are made automatically."]
    return "\n".join(lines) + "\n"


def write_excel(path: Path, summary: dict, retailers, campaigns, under, declines, candidates) -> None:
    kpi_table = pd.DataFrame({
        "KPI": KPIS,
        "This week": [summary["kpis_current"][k] for k in KPIS],
        "Previous week": [summary["kpis_previous"][k] for k in KPIS],
        "WoW change": [summary["week_over_week_change"][k] for k in KPIS],
    })
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        pd.DataFrame({"Executive summary": summary["executive_summary_md"].splitlines()}).to_excel(
            xw, sheet_name="Executive Summary", index=False)
        kpi_table.to_excel(xw, sheet_name="KPIs", index=False)
        retailers.to_excel(xw, sheet_name="Retailers", index=False)
        campaigns.to_excel(xw, sheet_name="Campaigns", index=False)
        under.to_excel(xw, sheet_name="Underperformers", index=False)
        declines.to_excel(xw, sheet_name="Declining WoW", index=False)
        if not candidates.empty:
            candidates = candidates.assign(supporting_metrics=candidates["supporting_metrics"].map(json.dumps),
                                           status="pending human review")
        candidates.to_excel(xw, sheet_name="Recommendations", index=False)
        pd.DataFrame({"Notes": [
            "SYNTHETIC DATA generated by data/generate_synthetic_data.py (seed 42).",
            "Metrics use ratio-of-sums: ROAS = revenue / spend over the period, not an average of daily ROAS.",
            "Profit = revenue x gross margin - spend, only for products with cost data.",
            "Recommendations are suggestions for human review. Nothing is executed against retailer accounts.",
        ]}).to_excel(xw, sheet_name="Data Notes", index=False)
        for ws in xw.book.worksheets:
            for cell in ws[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="1F3A5F")
            for i, col in enumerate(ws.columns, start=1):
                width = max(len(str(c.value)) if c.value is not None else 0 for c in col)
                ws.column_dimensions[get_column_letter(i)].width = min(max(12, width + 2), 110)
            ws.freeze_panes = "A2"


def run_and_log(trigger: str, week_end: date | None = None, engine: Engine | None = None) -> dict:
    """Run the workflow and record the run (success or failure) in report_runs."""
    write_engine = engine or db.get_engine()
    try:
        result = build_weekly_report(week_end, engine=engine)
        status, error, path = "success", None, result["files"]["excel"]
    except Exception as exc:  # recorded, then re-raised
        result, status, error, path = None, "failed", str(exc), None
    with write_engine.begin() as conn:
        conn.execute(insert(db.report_runs).values(
            trigger=trigger, status=status, error=error, file_path=path,
            period_start=(date.fromisoformat(result["week_start"]) if result else None),
            period_end=(date.fromisoformat(result["week_end"]) if result else None)))
    if error:
        raise RuntimeError(error)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Generate the weekly report now (manual run)")
    p.add_argument("--week-end", type=date.fromisoformat)
    args = p.parse_args()
    r = run_and_log("manual", args.week_end)
    print(r["executive_summary_md"])
    print(json.dumps(r["files"], indent=2))
