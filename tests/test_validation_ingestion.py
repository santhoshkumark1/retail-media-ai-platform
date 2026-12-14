import io

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.ingestion import fetch_from_retailer_api, ingest_upload, read_upload
from backend.validation import SchemaError, validate_performance
from database import db

GOOD = {"campaign_id": "AMZ-C001", "retailer": "Amazon", "product": "X", "date": "2026-11-01", "impressions": "100",
        "clicks": "10", "ad_spend": "5.5", "conversions": "1", "attributed_revenue": "20"}


def test_messy_file_rejections(messy_csv_bytes):
    r = validate_performance(read_upload(messy_csv_bytes, "messy.csv"))
    assert r.rows_received == 13 and r.rows_loaded == 6
    assert r.issues == {"missing_required_value": 1, "invalid_date": 1, "invalid_number_clicks": 1,
                        "clicks_exceed_impressions": 1, "unknown_retailer": 1, "suspicious_text": 1,
                        "exact_duplicate": 1}
    assert set(r.clean["retailer"]) <= {"Amazon", "Walmart", "Target"}  # "AMAZON" normalized
    assert "rejection_reason" in r.rejected.columns


def test_missing_columns_is_schema_error():
    with pytest.raises(SchemaError, match="Missing required columns"):
        validate_performance(pd.DataFrame([{"campaign_id": "x"}]))


def test_header_aliases_are_mapped():
    raw = pd.DataFrame([{**{k: v for k, v in GOOD.items() if k not in ("ad_spend", "attributed_revenue")},
                         "Spend": "5.5", "Sales": "20"}])
    r = validate_performance(raw)
    assert r.rows_loaded == 1 and r.clean.loc[0, "ad_spend"] == 5.5


def test_conflicting_duplicates_and_inconsistent_attributes():
    raw = pd.DataFrame([GOOD, {**GOOD, "clicks": "9"},                                # conflict same day
                        {**GOOD, "date": "2026-11-02"}, {**GOOD, "date": "2026-11-03", "retailer": "Target"}])
    r = validate_performance(raw)
    assert r.issues["conflicting_duplicate_campaign_date"] == 2
    assert r.issues["inconsistent_campaign_attributes"] == 2
    assert r.rows_loaded == 0


def test_business_rules():
    raw = pd.DataFrame([{**GOOD, "conversions": "11"}, {**GOOD, "date": "2026-11-05", "ad_spend": "-1"},
                        {**GOOD, "date": "2026-11-06", "conversions": "0"}, {**GOOD, "date": "2026-11-07", "clicks": "1.5"}])
    r = validate_performance(raw)
    assert r.issues == {"conversions_exceed_clicks": 1, "negative_value": 1, "revenue_without_conversions": 1,
                        "non_integer_clicks": 1}


def test_upload_limits(monkeypatch):
    with pytest.raises(SchemaError, match="Unsupported file type"):
        read_upload(b"x", "data.json")
    monkeypatch.setenv("MAX_UPLOAD_MB", "0")
    with pytest.raises(SchemaError, match="upload limit"):
        read_upload(b"a,b\n1,2\n", "x.csv")


def test_excel_upload_and_idempotent_upsert(seeded_db):
    from backend.ingestion import SEED_PERFORMANCE
    df = pd.read_csv(SEED_PERFORMANCE).head(50)
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    with seeded_db.connect() as c:
        before = c.execute(select(func.count()).select_from(db.ad_performance)).scalar()
    out1 = ingest_upload(buf.getvalue(), "x.xlsx", engine=seeded_db)
    out2 = ingest_upload(buf.getvalue(), "x.xlsx", engine=seeded_db)
    with seeded_db.connect() as c:
        after = c.execute(select(func.count()).select_from(db.ad_performance)).scalar()
        ctype = c.execute(select(db.campaigns.c.campaign_type).where(db.campaigns.c.campaign_id == "AMZ-C001")).scalar()
    assert out1["rows_valid"] == out2["rows_valid"] == 50
    assert before == after  # same campaign/date keys replaced, not duplicated
    assert ctype == "Sponsored Products"


def test_simulated_retailer_api_pagination_and_mapping():
    from backend.main import app

    with TestClient(app) as client:
        assert client.get("/simulated-retailers/amazon/v1/campaign-reports",
                          params={"start_date": "2026-11-01", "end_date": "2026-11-02"}).status_code == 401
        df = fetch_from_retailer_api("walmart", "2026-11-01", "2026-11-30", client=client)
    assert len(df) == 12 * 30  # 12 Walmart campaigns x 30 days, across pages of 500
    assert {"campaign_id", "ad_spend", "attributed_revenue", "conversions"} <= set(df.columns)
    assert (df["retailer"] == "Walmart").all()
    assert validate_performance(df).rows_rejected == 0
