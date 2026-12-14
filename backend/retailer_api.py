"""SIMULATED retailer advertising APIs (Amazon / Walmart / Target).

These endpoints imitate the *shape* of real retail media reporting APIs so the ingestion
pipeline can be exercised end to end: API-key header, pagination, and retailer-specific
field names that must be mapped to our canonical schema. They serve the synthetic CSV.
They are NOT connected to any real retailer.
"""
from __future__ import annotations

import os
from datetime import date
from functools import lru_cache

import pandas as pd
from fastapi import APIRouter, Header, HTTPException, Query

from backend.config import PROJECT_ROOT

router = APIRouter(prefix="/simulated-retailers", tags=["simulated retailer APIs"])

# Each retailer "speaks" its own field names. ingestion.normalize_retailer_payload maps them back.
FIELD_MAPS = {
    "amazon": {"campaignId": "campaign_id", "campaignName": "campaign_name", "advertisedProduct": "product",
               "asin": "product_id", "reportDate": "date", "impressions": "impressions", "clicks": "clicks",
               "cost": "ad_spend", "purchases14d": "conversions", "sales14d": "attributed_revenue"},
    "walmart": {"campaign_id": "campaign_id", "campaign_name": "campaign_name", "item_name": "product",
                "item_id": "product_id", "date": "date", "impressions": "impressions", "clicks": "clicks",
                "ad_spend": "ad_spend", "orders": "conversions", "attributed_sales": "attributed_revenue"},
    "target": {"CampaignID": "campaign_id", "CampaignName": "campaign_name", "Product": "product",
               "TCIN": "product_id", "Day": "date", "Impressions": "impressions", "Clicks": "clicks",
               "Spend": "ad_spend", "Conversions": "conversions", "Revenue": "attributed_revenue"},
}
RETAILER_NAMES = {"amazon": "Amazon", "walmart": "Walmart", "target": "Target"}


@lru_cache(maxsize=1)
def _source() -> pd.DataFrame:
    return pd.read_csv(PROJECT_ROOT / "data" / "raw" / "campaign_performance_synthetic.csv")


@router.get("/{retailer}/v1/campaign-reports")
def campaign_reports(
    retailer: str,
    start_date: date = Query(...),
    end_date: date = Query(...),
    page: int = Query(1, ge=1),
    page_size: int = Query(500, ge=1, le=1000),
    x_api_key: str | None = Header(default=None),
):
    retailer = retailer.lower()
    if retailer not in FIELD_MAPS:
        raise HTTPException(404, f"Unknown simulated retailer '{retailer}'")
    if x_api_key != os.getenv("SIMULATED_RETAILER_API_KEY", "simulated-demo-key"):
        raise HTTPException(401, "Invalid or missing X-Api-Key (simulated)")
    if start_date > end_date:
        raise HTTPException(422, "start_date must be on or before end_date")
    df = _source()
    df = df[(df["retailer"] == RETAILER_NAMES[retailer]) & (df["date"] >= str(start_date)) & (df["date"] <= str(end_date))]
    inverse = {canon: native for native, canon in FIELD_MAPS[retailer].items()}
    out = df[list(inverse)].rename(columns=inverse)
    total = len(out)
    chunk = out.iloc[(page - 1) * page_size : page * page_size]
    return {
        "simulated": True,
        "retailer": RETAILER_NAMES[retailer],
        "data": chunk.to_dict("records"),
        "pagination": {"page": page, "page_size": page_size, "total": total, "has_more": page * page_size < total},
    }


def normalize_retailer_payload(retailer: str, df: pd.DataFrame) -> pd.DataFrame:
    """Map a retailer's native field names to the canonical schema and add the retailer column."""
    retailer = retailer.lower()
    out = df.rename(columns=FIELD_MAPS[retailer])
    out["retailer"] = RETAILER_NAMES[retailer]
    return out
