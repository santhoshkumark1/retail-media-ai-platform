from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st
from sqlalchemy import select
from ui import page_header  # noqa: I001

from backend.config import get_settings
from backend.ingestion import ingest_upload
from backend.validation import SchemaError
from database import db

page_header("Data Ingestion", "Upload CSV / Excel exports or pull from the simulated retailer APIs", eyebrow="Data pipeline")
settings = get_settings()

t1, t2 = st.tabs(["Upload file", "Simulated retailer API"])
with t1:
    st.caption("Required columns: campaign_id, retailer, product, date, impressions, clicks, ad_spend, conversions, "
               "attributed_revenue (common aliases such as Spend / Sales are mapped automatically). "
               f"Max {settings.max_upload_mb} MB. Try `data/sample_uploads/messy_campaign_export.csv`.")
    up = st.file_uploader("CSV or Excel", type=["csv", "xlsx"])
    if up and st.button("Validate & load", type="primary"):
        try:
            res = ingest_upload(up.getvalue(), up.name)
            st.cache_data.clear()
            c = st.columns(3)
            c[0].metric("Rows received", res["rows_received"])
            c[1].metric("Loaded", res["rows_valid"])
            c[2].metric("Rejected", res["rows_rejected"])
            if res["issues"]:
                st.write("**Validation issues**")
                st.dataframe(pd.DataFrame(res["issues"].items(), columns=["issue", "rows"]), hide_index=True)
                st.write("**Rejected rows (first 20)**")
                st.dataframe(pd.DataFrame(res["rejected_preview"]), hide_index=True, width="stretch")
        except SchemaError as exc:
            st.error(str(exc))
with t2:
    st.caption("Calls the FastAPI simulated endpoints (`/simulated-retailers/...`), maps retailer-specific field "
               "names, validates and loads. Requires the API service to be running.")
    retailer = st.selectbox("Retailer", ["amazon", "walmart", "target"])
    d = st.date_input("Date range", (date(2026, 11, 1), date(2026, 11, 30)))
    if st.button("Pull & load") and isinstance(d, tuple) and len(d) == 2:
        import httpx

        from backend.ingestion import ingest_from_retailer_api
        try:
            res = ingest_from_retailer_api(retailer, str(d[0]), str(d[1]))
            st.cache_data.clear()
            st.success(f"Loaded {res['rows_valid']} of {res['rows_received']} rows "
                       f"({res['rows_rejected']} rejected).")
        except httpx.HTTPError as exc:
            st.error(f"Simulated API unavailable at {settings.api_base_url}: {exc}")

st.subheader("Ingestion history")
with db.get_engine().connect() as conn:
    runs = pd.DataFrame(conn.execute(select(db.ingestion_runs).order_by(db.ingestion_runs.c.id.desc()).limit(50))
                        .mappings().all())
if runs.empty:
    st.caption("No ingestion runs yet.")
else:
    st.dataframe(runs, hide_index=True, width="stretch")
