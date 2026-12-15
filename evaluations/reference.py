"""Independent reference answers for the evaluation set.

Deliberately does NOT import backend.metrics or backend.analytics: it recomputes expected values
straight from the raw synthetic CSV with plain pandas, so an error in the application's metric
code cannot also hide in the expected values.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

CSV = Path(__file__).resolve().parent.parent / "data" / "raw" / "campaign_performance_synthetic.csv"


def _load() -> pd.DataFrame:
    df = pd.read_csv(CSV, parse_dates=["date"])
    return df


def _ratios(g: pd.DataFrame) -> pd.DataFrame:
    g = g.copy()
    g["roas"] = g["attributed_revenue"] / g["ad_spend"]
    return g


def _sum(df, keys):
    cols = ["impressions", "clicks", "ad_spend", "conversions", "attributed_revenue"]
    return _ratios(df.groupby(keys)[cols].sum().reset_index())


def reference_answers() -> dict:
    df = _load()
    out: dict = {}

    camp = _sum(df, ["campaign_id", "retailer"]).sort_values("roas")
    out["lowest_roas_5"] = camp.head(5)[["campaign_id", "roas", "ad_spend"]].to_dict("records")
    wmt = camp[camp["retailer"] == "Walmart"]
    out["lowest_roas_walmart_5"] = wmt.head(5)[["campaign_id", "roas"]].to_dict("records")

    ret = _sum(df, ["retailer"]).sort_values("roas", ascending=False)
    out["retailer_roas"] = dict(zip(ret["retailer"], ret["roas"]))
    out["retailer_revenue"] = dict(zip(ret["retailer"], ret["attributed_revenue"]))
    out["best_retailer"] = ret.iloc[0]["retailer"]

    tot = df[["ad_spend", "attributed_revenue"]].sum()
    out["overall"] = {"ad_spend": tot["ad_spend"], "attributed_revenue": tot["attributed_revenue"],
                      "roas": tot["attributed_revenue"] / tot["ad_spend"]}
    tgt = df[df["retailer"] == "Target"][["ad_spend", "attributed_revenue"]].sum()
    out["target_overall"] = {"ad_spend": tgt["ad_spend"], "roas": tgt["attributed_revenue"] / tgt["ad_spend"]}

    end = df["date"].max()
    cur = df[df["date"] > end - pd.Timedelta(days=14)]
    prev = df[(df["date"] <= end - pd.Timedelta(days=14)) & (df["date"] > end - pd.Timedelta(days=28))]
    c, p = _sum(cur, ["campaign_id"]).set_index("campaign_id"), _sum(prev, ["campaign_id"]).set_index("campaign_id")
    roas_chg = (c["roas"] - p["roas"]) / p["roas"]
    rev_chg = (c["attributed_revenue"] - p["attributed_revenue"]) / p["attributed_revenue"]
    declining = sorted(set(roas_chg[roas_chg <= -0.20].index) | set(rev_chg[rev_chg <= -0.20].index))
    out["declining_14d"] = declining
    out["wmt_c002_roas_change_14d"] = float(roas_chg["WMT-C002"])

    # weekly report: latest complete Mon-Sun week
    week_end = end - pd.Timedelta(days=(end.weekday() + 1) % 7)
    wk = df[(df["date"] > week_end - pd.Timedelta(days=7)) & (df["date"] <= week_end)]
    out["weekly"] = {"week_end": str(week_end.date()), "ad_spend": wk["ad_spend"].sum(),
                     "attributed_revenue": wk["attributed_revenue"].sum(),
                     "roas": wk["attributed_revenue"].sum() / wk["ad_spend"].sum()}

    # Extra references for the harder dev / held-out cases.
    out["lowest_roas_amazon_1"] = camp[camp["retailer"] == "Amazon"].head(1)[["campaign_id", "roas"]].to_dict("records")[0]
    out["lowest_roas_target_5"] = camp[camp["retailer"] == "Target"].head(5)[["campaign_id", "roas"]].to_dict("records")
    out["top_revenue_retailer"] = ret.sort_values("attributed_revenue", ascending=False).iloc[0]["retailer"]
    wmt_tot = df[df["retailer"] == "Walmart"][["ad_spend", "attributed_revenue"]].sum()
    out["walmart_overall"] = {"roas": wmt_tot["attributed_revenue"] / wmt_tot["ad_spend"]}
    out["retailers"] = sorted(df["retailer"].unique().tolist())

    out["roas_below_1"] = sorted(camp[(camp["roas"] < 1.0) & (camp["ad_spend"] >= 1000)]["campaign_id"])
    return out


if __name__ == "__main__":
    import json

    print(json.dumps(reference_answers(), indent=2, default=float))
