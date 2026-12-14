"""Analytics services shared by the dashboard, the REST API, the MCP server and reports.

All functions are read-only and take an optional SQLAlchemy engine; by default they use
the READ-ONLY engine, which is what the AI layer must use.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from backend.metrics import aggregate, round_metrics
from database import db

PERFORMANCE_SQL = """
SELECT a.campaign_id, c.campaign_name, c.retailer, c.campaign_type, c.product_id,
       p.product, p.category, p.gross_margin_pct,
       a.date, a.impressions, a.clicks, a.ad_spend, a.conversions, a.attributed_revenue
FROM ad_performance a
JOIN campaigns c ON c.campaign_id = a.campaign_id
LEFT JOIN products p ON p.product_id = c.product_id
WHERE 1=1
"""

SORTABLE = {"roas", "ad_spend", "attributed_revenue", "ctr", "cpc", "cvr", "acos", "conversions", "campaign_profit"}


@dataclass
class Filters:
    start_date: date | None = None
    end_date: date | None = None
    retailers: list[str] = field(default_factory=list)
    campaign_ids: list[str] = field(default_factory=list)
    campaign_types: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)


def _engine(engine: Engine | None) -> Engine:
    return engine or db.get_engine(readonly=True)


def load_performance(filters: Filters | None = None, engine: Engine | None = None) -> pd.DataFrame:
    """Load daily rows with campaign/product attributes. Filters are bound parameters (no SQL injection)."""
    f = filters or Filters()
    sql, params = PERFORMANCE_SQL, {}
    if f.start_date:
        sql += " AND a.date >= :start_date"
        params["start_date"] = f.start_date
    if f.end_date:
        sql += " AND a.date <= :end_date"
        params["end_date"] = f.end_date
    for name, column, values in [
        ("retailer", "c.retailer", f.retailers),
        ("cid", "a.campaign_id", f.campaign_ids),
        ("ctype", "c.campaign_type", f.campaign_types),
        ("cat", "p.category", f.categories),
    ]:
        if values:
            keys = [f"{name}{i}" for i in range(len(values))]
            sql += f" AND {column} IN ({', '.join(':' + k for k in keys)})"
            params.update(dict(zip(keys, values)))
    with _engine(engine).connect() as conn:
        df = pd.read_sql(text(sql), conn, params=params)
    if not df.empty:
        df["date"] = pd.to_datetime(df["date"]).dt.date
        df["gross_margin_pct"] = pd.to_numeric(df["gross_margin_pct"], errors="coerce")
    return df


def data_coverage(engine: Engine | None = None) -> dict:
    df = load_performance(engine=engine)
    if df.empty:
        return {"rows": 0, "message": "No data loaded yet."}
    return {
        "rows": int(len(df)),
        "campaigns": int(df["campaign_id"].nunique()),
        "retailers": sorted(df["retailer"].unique().tolist()),
        "start_date": str(df["date"].min()),
        "end_date": str(df["date"].max()),
        "products_without_cost_data": sorted(df.loc[df["gross_margin_pct"].isna(), "product"].unique().tolist()),
        "data_label": "SYNTHETIC demo data" if df["campaign_id"].str.match(r"^(AMZ|WMT|TGT)-C\d{3}$").all() else "mixed/uploaded",
    }


def kpi_summary(filters: Filters | None = None, engine: Engine | None = None) -> dict:
    df = load_performance(filters, engine)
    if df.empty:
        return {}
    row = round_metrics(aggregate(df)).iloc[0].to_dict()
    row["campaigns"] = int(df["campaign_id"].nunique())
    row["start_date"], row["end_date"] = str(df["date"].min()), str(df["date"].max())
    return _clean(row)


def campaign_metrics(filters: Filters | None = None, sort_by: str = "roas", ascending: bool = False,
                     limit: int | None = None, engine: Engine | None = None) -> pd.DataFrame:
    if sort_by not in SORTABLE:
        raise ValueError(f"sort_by must be one of {sorted(SORTABLE)}")
    df = load_performance(filters, engine)
    if df.empty:
        return df
    out = aggregate(df, ["campaign_id", "campaign_name", "retailer", "campaign_type", "product", "category"])
    out = round_metrics(out).sort_values(sort_by, ascending=ascending, na_position="last")
    return out.head(limit) if limit else out


def retailer_comparison(filters: Filters | None = None, engine: Engine | None = None) -> pd.DataFrame:
    df = load_performance(filters, engine)
    if df.empty:
        return df
    out = aggregate(df, ["retailer"])
    out["campaigns"] = out["retailer"].map(df.groupby("retailer")["campaign_id"].nunique())
    out["share_of_spend"] = out["ad_spend"] / out["ad_spend"].sum()
    out["share_of_revenue"] = out["attributed_revenue"] / out["attributed_revenue"].sum()
    return round_metrics(out).sort_values("roas", ascending=False).reset_index(drop=True)


def underperforming_campaigns(roas_threshold: float = 2.0, min_spend: float = 1000.0,
                              filters: Filters | None = None, engine: Engine | None = None) -> pd.DataFrame:
    """Campaigns with ROAS below the threshold AND enough spend to matter."""
    camp = campaign_metrics(filters, sort_by="roas", ascending=True, engine=engine)
    if camp.empty:
        return camp
    flagged = camp[(camp["roas"] < roas_threshold) & (camp["ad_spend"] >= min_spend)].copy()
    flagged["reason"] = flagged.apply(
        lambda r: f"ROAS {r.roas:.2f} below target {roas_threshold:.2f} on ${r.ad_spend:,.0f} spend", axis=1
    )
    return flagged.reset_index(drop=True)


def trend(filters: Filters | None = None, freq: str = "W", by: str | None = None,
          engine: Engine | None = None, complete_weeks_only: bool = True) -> pd.DataFrame:
    """Time series aggregated by day ('D') or ISO week starting Monday ('W'), optionally split by a dimension."""
    df = load_performance(filters, engine)
    if df.empty:
        return df
    dates = pd.to_datetime(df["date"])
    df["period"] = (dates - pd.to_timedelta(dates.dt.day_of_week, unit="D")).dt.date if freq == "W" else df["date"]
    if freq == "W" and complete_weeks_only:
        days_per_week = df.groupby("period")["date"].nunique()
        df = df[df["period"].isin(days_per_week[days_per_week == 7].index)]  # partial weeks would look like drops
    out = aggregate(df, ["period"] + ([by] if by else []))
    return round_metrics(out).sort_values("period")


def performance_change(period_days: int = 14, end_date: date | None = None, level: str = "campaign",
                       filters: Filters | None = None, engine: Engine | None = None) -> dict:
    """Compare the last `period_days` with the previous `period_days` and attribute the change.

    Decomposition (exact in log space, so contributions add up):
        Revenue = Impressions x CTR x CVR x AOV
        ROAS    = CVR x AOV / CPC
    """
    if level not in {"campaign", "retailer"}:
        raise ValueError("level must be 'campaign' or 'retailer'")
    base = filters or Filters()
    all_df = load_performance(Filters(retailers=base.retailers, campaign_ids=base.campaign_ids,
                                      campaign_types=base.campaign_types, categories=base.categories), engine)
    if all_df.empty:
        return {"rows": [], "message": "No data."}
    end = end_date or all_df["date"].max()
    cur_start = end - timedelta(days=period_days - 1)
    prev_end = cur_start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=period_days - 1)
    keys = ["campaign_id", "campaign_name", "retailer"] if level == "campaign" else ["retailer"]
    cur = aggregate(all_df[(all_df["date"] >= cur_start) & (all_df["date"] <= end)], keys)
    prev = aggregate(all_df[(all_df["date"] >= prev_start) & (all_df["date"] <= prev_end)], keys)
    m = cur.merge(prev, on=keys, suffixes=("_current", "_previous"))

    rows = []
    for r in m.to_dict("records"):
        def chg(metric, r=r):
            a, b = r[f"{metric}_current"], r[f"{metric}_previous"]
            return None if not b or pd.isna(a) or pd.isna(b) else (a - b) / b

        def logc(metric, r=r):
            a, b = r[f"{metric}_current"], r[f"{metric}_previous"]
            return 0.0 if not a or not b or pd.isna(a) or pd.isna(b) else float(np.log(a / b))

        revenue_drivers = {"impressions": logc("impressions"), "ctr": logc("ctr"), "cvr": logc("cvr"), "aov": logc("aov")}
        roas_drivers = {"cvr": logc("cvr"), "aov": logc("aov"), "cpc": -logc("cpc")}
        row = {k: r[k] for k in keys}
        row.update({
            "roas_previous": r["roas_previous"], "roas_current": r["roas_current"], "roas_change_pct": chg("roas"),
            "revenue_previous": r["attributed_revenue_previous"], "revenue_current": r["attributed_revenue_current"],
            "revenue_change_pct": chg("attributed_revenue"), "spend_change_pct": chg("ad_spend"),
            "ctr_change_pct": chg("ctr"), "cvr_change_pct": chg("cvr"), "cpc_change_pct": chg("cpc"),
            "aov_change_pct": chg("aov"), "impressions_change_pct": chg("impressions"),
            "primary_revenue_driver": min(revenue_drivers, key=revenue_drivers.get),
            "primary_roas_driver": min(roas_drivers, key=roas_drivers.get),
        })
        rows.append(_clean(row, digits=4))
    rows.sort(key=lambda x: (x["roas_change_pct"] if x["roas_change_pct"] is not None else 0)
              + (x["revenue_change_pct"] if x["revenue_change_pct"] is not None else 0))
    return {
        "current_period": {"start": str(cur_start), "end": str(end)},
        "previous_period": {"start": str(prev_start), "end": str(prev_end)},
        "level": level,
        "rows": rows,
    }


def declining_campaigns(period_days: int = 14, threshold_pct: float = -0.20, end_date: date | None = None,
                        filters: Filters | None = None, engine: Engine | None = None) -> dict:
    """Campaigns whose ROAS or revenue fell by more than |threshold_pct| period over period."""
    result = performance_change(period_days, end_date, "campaign", filters, engine)
    result["rows"] = [
        r for r in result.get("rows", [])
        if (r["roas_change_pct"] is not None and r["roas_change_pct"] <= threshold_pct)
        or (r["revenue_change_pct"] is not None and r["revenue_change_pct"] <= threshold_pct)
    ]
    result["threshold_pct"] = threshold_pct
    return result


def _clean(d: dict, digits: int = 6) -> dict:
    """JSON-safe values: NaN -> None, numpy -> python, round floats."""
    out = {}
    for k, v in d.items():
        if isinstance(v, (np.floating, float)):
            out[k] = None if pd.isna(v) else round(float(v), digits)
        elif isinstance(v, np.integer):
            out[k] = int(v)
        elif isinstance(v, (date, pd.Timestamp)):
            out[k] = str(v)[:10]
        else:
            out[k] = v
    return out


def df_records(df: pd.DataFrame, digits: int = 6) -> list[dict]:
    return [_clean(r, digits) for r in df.to_dict("records")]
