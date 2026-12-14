"""Retail media metric definitions.

Rule: aggregate the raw counts FIRST, then compute ratios (ratio of sums).
Averaging daily ROAS values would over-weight low-spend days.

    CTR   = clicks / impressions
    CPC   = ad_spend / clicks
    CVR   = conversions / clicks                (conversion rate)
    ROAS  = attributed_revenue / ad_spend
    ACoS  = ad_spend / attributed_revenue       (advertising cost of sales)
    CPA   = ad_spend / conversions
    AOV   = attributed_revenue / conversions
    Campaign profit = attributed_revenue * gross_margin_pct - ad_spend

Profit is only computed for rows whose product has a known gross margin. For a
group, profit covers only those rows, and `profit_coverage_pct` reports what share
of spend that is. Missing cost data is never guessed.

Division by zero returns NaN (shown as "n/a"), never 0 or infinity.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SUM_COLUMNS = ["impressions", "clicks", "ad_spend", "conversions", "attributed_revenue"]
METRIC_COLUMNS = ["ctr", "cpc", "cvr", "roas", "acos", "cpa", "aov"]


def safe_div(numerator, denominator):
    """Safe division for scalars (-> float | None) or Series (-> Series with NaN)."""
    if isinstance(numerator, pd.Series) or isinstance(denominator, pd.Series):
        num = numerator.astype("float64") if isinstance(numerator, pd.Series) else numerator
        den = denominator.astype("float64") if isinstance(denominator, pd.Series) else denominator
        den = den.where(den != 0) if isinstance(den, pd.Series) else (np.nan if den == 0 else den)
        return (num / den).replace([np.inf, -np.inf], np.nan)
    if denominator is None or numerator is None or pd.isna(denominator) or pd.isna(numerator) or denominator == 0:
        return None
    return float(numerator) / float(denominator)


def add_profit_inputs(df: pd.DataFrame) -> pd.DataFrame:
    """Row-level helper columns used to aggregate profit only where margin is known."""
    out = df.copy()
    if "gross_margin_pct" not in out.columns:
        out["gross_margin_pct"] = np.nan
    margin = pd.to_numeric(out["gross_margin_pct"], errors="coerce")
    has_cost = margin.notna()
    out["_gross_profit"] = (out["attributed_revenue"] * margin).where(has_cost, 0.0)
    out["_spend_with_cost"] = out["ad_spend"].where(has_cost, 0.0)
    out["_has_cost"] = has_cost.astype(int)
    return out


def add_derived_metrics(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["ctr"] = safe_div(out["clicks"], out["impressions"])
    out["cpc"] = safe_div(out["ad_spend"], out["clicks"])
    out["cvr"] = safe_div(out["conversions"], out["clicks"])
    out["roas"] = safe_div(out["attributed_revenue"], out["ad_spend"])
    out["acos"] = safe_div(out["ad_spend"], out["attributed_revenue"])
    out["cpa"] = safe_div(out["ad_spend"], out["conversions"])
    out["aov"] = safe_div(out["attributed_revenue"], out["conversions"])
    if "_gross_profit" in out.columns:
        out["campaign_profit"] = (out["_gross_profit"] - out["_spend_with_cost"]).where(out["_has_cost"] > 0)
        out["profit_coverage_pct"] = safe_div(out["_spend_with_cost"], out["ad_spend"])
        out = out.drop(columns=["_gross_profit", "_spend_with_cost", "_has_cost"])
    return out


def aggregate(df: pd.DataFrame, by: list[str] | None = None) -> pd.DataFrame:
    """Sum raw counts by `by` (or overall), then compute ratio metrics and profit on the sums."""
    work = add_profit_inputs(df)
    sum_cols = SUM_COLUMNS + ["_gross_profit", "_spend_with_cost", "_has_cost"]
    if by:
        summed = work.groupby(by, dropna=False, observed=True)[sum_cols].sum().reset_index()
    else:
        summed = work[sum_cols].sum().to_frame().T
    return add_derived_metrics(summed)


def round_metrics(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for c in ["ctr", "cvr", "acos", "profit_coverage_pct"]:
        if c in out:
            out[c] = out[c].astype("float64").round(6)
    for c in ["cpc", "roas", "cpa", "aov", "ad_spend", "attributed_revenue", "campaign_profit"]:
        if c in out:
            out[c] = out[c].astype("float64").round(4)
    return out
