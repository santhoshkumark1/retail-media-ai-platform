"""Generate a SYNTHETIC retail media dataset (Amazon, Walmart, Target).

All numbers are simulated with a fixed random seed. They do not come from any
retailer and must not be read as real benchmarks.

Outputs (in data/raw/):
  campaign_performance_synthetic.csv   one row per campaign per day
  campaign_performance_synthetic.xlsx  same data, Excel format (upload demo)
  products_synthetic.csv               product catalog with gross margin (some missing on purpose)

Built-in story lines so the analytics have something to find:
  * Retailer baselines differ (Amazon highest volume, Target highest conversion rate).
  * A handful of campaigns have structurally low ROAS.
  * Three campaigns decline over the last 14 days (CTR drop, CVR drop, CPC inflation).

Run:  python -m data.generate_synthetic_data
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
START = date(2026, 9, 1)
END = date(2026, 11, 30)  # 91 days, inclusive
RAW_DIR = Path(__file__).resolve().parent / "raw"

RETAILERS = {
    # retailer: (impression scale, base CTR, base CVR, base CPC)
    "Amazon": (1.00, 0.0045, 0.105, 1.05),
    "Walmart": (0.70, 0.0040, 0.095, 0.85),
    "Target": (0.45, 0.0050, 0.120, 0.95),
}

# product_id, name, category, avg selling price, gross margin (None = cost data unavailable)
PRODUCTS = [
    ("P-1001", "HydraFresh Sparkling Water 12pk", "Beverages", 6.49, 0.32),
    ("P-1002", "PeakBrew Cold Brew Coffee", "Beverages", 4.99, 0.38),
    ("P-1003", "CrunchCraft Protein Bars 10ct", "Snacks", 14.99, 0.41),
    ("P-1004", "GoldenGrain Granola", "Snacks", 7.49, 0.36),
    ("P-1005", "PureGlow Facial Cleanser", "Beauty", 12.99, 0.55),
    ("P-1006", "SilkStrand Shampoo", "Beauty", 9.99, 0.50),
    ("P-1007", "BrightSmile Whitening Toothpaste", "Personal Care", 5.49, 0.45),
    ("P-1008", "TinyToes Baby Wipes 6pk", "Baby", 18.99, 0.28),
    ("P-1009", "PawPrime Grain-Free Dog Food", "Pet", 42.99, None),
    ("P-1010", "CleanWave Laundry Pods 42ct", "Household", 15.99, None),
]

CAMPAIGN_TYPES = ["Sponsored Products", "Sponsored Brands", "Display"]
TYPE_EFFECT = {"Sponsored Products": (1.0, 1.0, 1.0), "Sponsored Brands": (0.8, 0.85, 1.1), "Display": (2.2, 0.45, 0.7)}

# Campaign-level "story" overrides, keyed by campaign_id
LOW_ROAS = {"AMZ-C007": 0.35, "WMT-C004": 0.40, "TGT-C009": 0.45, "WMT-C011": 0.55}
DECLINES = {"AMZ-C003": "ctr_drop", "WMT-C002": "cvr_drop", "TGT-C005": "cpc_inflation"}
DECLINE_DAYS = 14


def build_campaigns(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    prefixes = {"Amazon": "AMZ", "Walmart": "WMT", "Target": "TGT"}
    for retailer in RETAILERS:
        for i in range(1, 13):
            product = PRODUCTS[(i - 1 + list(RETAILERS).index(retailer) * 3) % len(PRODUCTS)]
            ctype = CAMPAIGN_TYPES[(i - 1) % 3]
            cid = f"{prefixes[retailer]}-C{i:03d}"
            rows.append(
                {
                    "campaign_id": cid,
                    "campaign_name": f"{retailer} | {product[1]} | {ctype}",
                    "retailer": retailer,
                    "product_id": product[0],
                    "product": product[1],
                    "category": product[2],
                    "campaign_type": ctype,
                    "daily_budget": float(rng.choice([150, 250, 400, 600])),
                }
            )
    return pd.DataFrame(rows)


def generate(seed: int = SEED) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    campaigns = build_campaigns(rng)
    prices = {p[0]: p[3] for p in PRODUCTS}
    days = pd.date_range(START, END, freq="D")
    decline_start = pd.Timestamp(END) - pd.Timedelta(days=DECLINE_DAYS - 1)

    rows = []
    for c in campaigns.itertuples():
        scale, ctr0, cvr0, cpc0 = RETAILERS[c.retailer]
        imp_mult, ctr_mult, cvr_mult = TYPE_EFFECT[c.campaign_type]
        quality = rng.normal(1.0, 0.12)
        base_imps = 26000 * scale * imp_mult * (c.daily_budget / 300) * rng.uniform(0.8, 1.2)
        cvr_story = LOW_ROAS.get(c.campaign_id, 1.0)
        for d in days:
            weekday = 1.12 if d.weekday() >= 5 else 0.96
            # mild seasonal lift into November (holiday ramp)
            season = 1.0 + 0.25 * max(0, (d - pd.Timestamp(START)).days - 45) / 45
            ctr = ctr0 * ctr_mult * quality * rng.normal(1, 0.08)
            cvr = cvr0 * cvr_mult * cvr_story * rng.normal(1, 0.10)
            cpc = cpc0 * rng.normal(1, 0.06)
            if c.campaign_id in DECLINES and d >= decline_start:
                story = DECLINES[c.campaign_id]
                progress = ((d - decline_start).days + 1) / DECLINE_DAYS
                if story == "ctr_drop":
                    ctr *= 1 - 0.80 * progress
                elif story == "cvr_drop":
                    cvr *= 1 - 0.60 * progress
                elif story == "cpc_inflation":
                    cpc *= 1 + 0.90 * progress
            impressions = int(max(0, rng.poisson(base_imps * weekday * season)))
            clicks = int(rng.binomial(impressions, min(max(ctr, 0.0001), 0.5)))
            conversions = int(rng.binomial(clicks, min(max(cvr, 0.0001), 0.9)))
            spend = round(clicks * max(cpc, 0.05), 2)
            aov = prices[c.product_id] * rng.uniform(2.3, 3.5)  # basket incl. multi-unit orders
            revenue = round(conversions * aov, 2)
            rows.append(
                {
                    "campaign_id": c.campaign_id,
                    "campaign_name": c.campaign_name,
                    "retailer": c.retailer,
                    "product_id": c.product_id,
                    "product": c.product,
                    "category": c.category,
                    "campaign_type": c.campaign_type,
                    "date": d.date().isoformat(),
                    "impressions": impressions,
                    "clicks": clicks,
                    "ad_spend": spend,
                    "conversions": conversions,
                    "attributed_revenue": revenue,
                }
            )
    performance = pd.DataFrame(rows)
    products = pd.DataFrame(
        [{"product_id": p[0], "product": p[1], "category": p[2], "avg_price": p[3], "gross_margin_pct": p[4]} for p in PRODUCTS]
    )
    return performance, products


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--out", type=Path, default=RAW_DIR)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    perf, products = generate(args.seed)
    perf.to_csv(args.out / "campaign_performance_synthetic.csv", index=False)
    perf.to_excel(args.out / "campaign_performance_synthetic.xlsx", index=False, sheet_name="performance")
    products.to_csv(args.out / "products_synthetic.csv", index=False)
    print(f"SYNTHETIC DATA: {len(perf):,} rows, {perf.campaign_id.nunique()} campaigns, "
          f"{perf.date.min()} to {perf.date.max()} -> {args.out}")


if __name__ == "__main__":
    main()
