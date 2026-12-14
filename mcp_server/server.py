"""Retail Media Analytics MCP server.

Exposes reusable, READ-ONLY analytics tools over the Model Context Protocol (stdio).
Every query goes through the read-only database engine. There is deliberately no
"run SQL" tool and no tool that changes budgets.

Run standalone (e.g. for Claude Desktop / Claude Code / MCP Inspector):
    python -m mcp_server.server

Register with Claude Code (from the project root):
    claude mcp add retail-media -- .venv/bin/python -m mcp_server.server
"""
from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from backend import analytics  # noqa: E402
from backend.analytics import Filters  # noqa: E402
from backend.config import get_settings  # noqa: E402
from backend.recommendations import budget_review_candidates  # noqa: E402
from workflows.reporting import build_weekly_report  # noqa: E402

Retailer = Literal["Amazon", "Walmart", "Target"]
SortKey = Literal["roas", "ad_spend", "attributed_revenue", "ctr", "cpc", "cvr", "acos", "conversions", "campaign_profit"]
CAMPAIGN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")
SOURCE_NOTE = "Calculated from the read-only analytics database (SYNTHETIC demo data)."
CAMPAIGN_COLUMNS = ["campaign_id", "campaign_name", "retailer", "campaign_type", "product", "impressions", "clicks",
                    "ad_spend", "conversions", "attributed_revenue", "ctr", "cpc", "cvr", "roas", "acos",
                    "campaign_profit"]

server = MCPServer(
    name="retail-media-analytics",
    instructions=(
        "Read-only retail media analytics tools. Metrics use ratio-of-sums. ctr/cvr/acos are fractions "
        "(0.05 = 5%). Budget changes cannot be executed through this server."
    ),
)


def _date(value: str | None, name: str) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ToolError(f"{name} must be YYYY-MM-DD, got {value!r}") from exc


def _filters(start_date: str | None, end_date: str | None, retailer: str | None = None,
             campaign_id: str | None = None) -> Filters:
    if campaign_id and not CAMPAIGN_ID.match(campaign_id):
        raise ToolError("campaign_id contains invalid characters")
    s, e = _date(start_date, "start_date"), _date(end_date, "end_date")
    if s and e and s > e:
        raise ToolError("start_date must be on or before end_date")
    return Filters(start_date=s, end_date=e, retailers=[retailer] if retailer else [],
                   campaign_ids=[campaign_id.upper()] if campaign_id else [])


@server.tool()
def get_data_coverage() -> dict:
    """Describe the loaded data: date range, retailers, campaign count and products lacking cost data.
    Call this first when the question depends on dates (e.g. 'last week')."""
    return {**analytics.data_coverage(), "source": SOURCE_NOTE}


@server.tool()
def get_campaign_metrics(retailer: Retailer | None = None, campaign_id: str | None = None,
                         start_date: str | None = None, end_date: str | None = None,
                         sort_by: SortKey = "roas", ascending: bool = False, limit: int = 10) -> dict:
    """Campaign-level KPIs (spend, revenue, ROAS, ACoS, CTR, CPC, conversion rate, profit) over a date range.
    Use ascending=true with sort_by='roas' for the lowest-ROAS campaigns. Dates are YYYY-MM-DD; omit for all data."""
    limit = max(1, min(int(limit), 50))
    df = analytics.campaign_metrics(_filters(start_date, end_date, retailer, campaign_id), sort_by, ascending, limit)
    overall = analytics.kpi_summary(_filters(start_date, end_date, retailer, campaign_id))
    return {"campaigns": analytics.df_records(df[CAMPAIGN_COLUMNS] if not df.empty else df, 4),
            "totals_for_filter": overall, "sorted_by": sort_by, "ascending": ascending, "source": SOURCE_NOTE}


@server.tool()
def compare_retailers(start_date: str | None = None, end_date: str | None = None) -> dict:
    """Compare Amazon, Walmart and Target on spend, revenue, ROAS, ACoS, CTR, CPC, conversion rate and profit.
    Rows are sorted by ROAS (best first)."""
    df = analytics.retailer_comparison(_filters(start_date, end_date))
    return {"retailers": analytics.df_records(df, 4), "ranking_metric": "roas", "source": SOURCE_NOTE}


@server.tool()
def find_underperforming_campaigns(roas_threshold: float | None = None, min_spend: float | None = None,
                                   retailer: Retailer | None = None, start_date: str | None = None,
                                   end_date: str | None = None) -> dict:
    """Campaigns whose ROAS is below a threshold (default from settings, 2.0x) with at least `min_spend` spend."""
    s = get_settings()
    thr = s.roas_threshold if roas_threshold is None else float(roas_threshold)
    ms = s.min_spend_for_review if min_spend is None else float(min_spend)
    if not 0 < thr <= 50 or ms < 0:
        raise ToolError("roas_threshold must be in (0, 50] and min_spend >= 0")
    df = analytics.underperforming_campaigns(thr, ms, _filters(start_date, end_date, retailer))
    cols = ["campaign_id", "campaign_name", "retailer", "ad_spend", "attributed_revenue", "roas", "acos",
            "campaign_profit", "reason"]
    return {"roas_threshold": thr, "min_spend": ms, "count": len(df),
            "campaigns": analytics.df_records(df[cols] if not df.empty else df, 4), "source": SOURCE_NOTE}


@server.tool()
def analyze_performance_change(period_days: int = 14, level: Literal["campaign", "retailer"] = "campaign",
                               retailer: Retailer | None = None, campaign_id: str | None = None,
                               end_date: str | None = None, only_declines: bool = False) -> dict:
    """Explain why performance changed: compares the last `period_days` with the previous `period_days` and
    attributes the change to drivers. Revenue = impressions x CTR x CVR x AOV; ROAS = CVR x AOV / CPC.
    only_declines=true returns campaigns whose ROAS or revenue fell 20%+."""
    period_days = max(7, min(int(period_days), 45))
    f = _filters(None, None, retailer, campaign_id)
    end = _date(end_date, "end_date")
    if only_declines:
        result = analytics.declining_campaigns(period_days, end_date=end, filters=f)
    else:
        result = analytics.performance_change(period_days, end, level, f)
    result["source"] = SOURCE_NOTE
    return result


@server.tool()
def get_budget_review_candidates(roas_threshold: float | None = None, min_spend: float | None = None,
                                 period_days: int = 14) -> dict:
    """Rule-based list of campaigns to REVIEW for budget adjustments, each with supporting metrics.
    These are suggestions for human approval only; this tool cannot change any budget."""
    s = get_settings()
    recs = budget_review_candidates(s.roas_threshold if roas_threshold is None else float(roas_threshold),
                                    s.min_spend_for_review if min_spend is None else float(min_spend),
                                    max(7, min(int(period_days), 45)))
    return {"candidates": recs, "count": len(recs), "requires_human_approval": True, "source": SOURCE_NOTE}


@server.tool()
def generate_weekly_report(week_end: str | None = None) -> dict:
    """Generate the weekly performance report (Excel workbook + executive summary) for the Mon-Sun week ending
    `week_end` (a Sunday, YYYY-MM-DD). Defaults to the latest complete week. Returns KPIs, WoW changes and file paths."""
    return {**build_weekly_report(_date(week_end, "week_end")), "source": SOURCE_NOTE}


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
