"""Ingestion pipeline: file / simulated-API -> validation -> PostgreSQL.

    python -m backend.ingestion --seed            # load the bundled synthetic dataset
    python -m backend.ingestion --file my.xlsx    # load a CSV or Excel export
"""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path

import httpx
import pandas as pd
from sqlalchemy import delete, insert, select, tuple_, update
from sqlalchemy.engine import Engine

from backend.config import PROJECT_ROOT, get_settings
from backend.validation import SchemaError, ValidationResult, validate_performance
from database import db

RAW_DIR = PROJECT_ROOT / "data" / "raw"
SEED_PERFORMANCE = RAW_DIR / "campaign_performance_synthetic.csv"
SEED_PRODUCTS = RAW_DIR / "products_synthetic.csv"
ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls"}


def read_upload(content: bytes, filename: str) -> pd.DataFrame:
    """Parse uploaded bytes as CSV or Excel. Enforces extension + size limits."""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise SchemaError(f"Unsupported file type '{ext}'. Use CSV or Excel (.xlsx).")
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise SchemaError(f"File exceeds the {get_settings().max_upload_mb} MB upload limit.")
    try:
        if ext == ".csv":
            return pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False)
        return pd.read_excel(io.BytesIO(content), dtype=str, keep_default_na=False)
    except Exception as exc:  # malformed file
        raise SchemaError(f"Could not parse file: {exc}") from exc


def _upsert_reference_data(conn, clean: pd.DataFrame) -> None:
    existing_products = {r[0] for r in conn.execute(select(db.products.c.product_id))}
    prod_cols = [c for c in ["product_id", "product", "category"] if c in clean.columns]
    new_products = clean[prod_cols].drop_duplicates("product_id")
    new_products = new_products[~new_products["product_id"].isin(existing_products)]
    if not new_products.empty:
        conn.execute(insert(db.products), new_products.to_dict("records"))

    camp_cols = [c for c in ["campaign_id", "campaign_name", "retailer", "product_id", "campaign_type"] if c in clean.columns]
    campaigns = clean[camp_cols].drop_duplicates("campaign_id")
    existing = {r[0] for r in conn.execute(select(db.campaigns.c.campaign_id))}
    new_rows = campaigns[~campaigns["campaign_id"].isin(existing)]
    if not new_rows.empty:
        conn.execute(insert(db.campaigns), new_rows.to_dict("records"))
    # Existing campaigns: update only the attributes this source provided (others are preserved).
    for rec in campaigns[campaigns["campaign_id"].isin(existing)].to_dict("records"):
        values = {k: v for k, v in rec.items() if k != "campaign_id" and v is not None and not pd.isna(v)}
        if values:
            conn.execute(update(db.campaigns).where(db.campaigns.c.campaign_id == rec["campaign_id"]).values(**values))


def store_validated(result: ValidationResult, source: str, filename: str | None, engine: Engine | None = None) -> int:
    """Write clean rows (upsert on campaign_id+date) and an ingestion_runs audit record."""
    engine = engine or db.get_engine()
    clean = result.clean
    with engine.begin() as conn:
        run_id = conn.execute(
            insert(db.ingestion_runs).values(
                source=source,
                filename=filename,
                rows_received=result.rows_received,
                rows_loaded=result.rows_loaded,
                rows_rejected=result.rows_rejected,
                issues_json=json.dumps(result.issues),
                status="loaded" if result.rows_loaded else "rejected",
            )
        ).inserted_primary_key[0]
        if clean.empty:
            return run_id
        if "product_id" not in clean.columns:
            clean = clean.assign(
                product_id=clean["product"].str.upper().str.replace(r"[^A-Z0-9]+", "-", regex=True).str[:32]
            )
        _upsert_reference_data(conn, clean)
        keys = list(zip(clean["campaign_id"], clean["date"]))
        for i in range(0, len(keys), 500):  # chunked delete keeps parameter counts small
            chunk = keys[i : i + 500]
            conn.execute(
                delete(db.ad_performance).where(
                    tuple_(db.ad_performance.c.campaign_id, db.ad_performance.c.date).in_(chunk)
                )
            )
        perf_cols = ["campaign_id", "date", "impressions", "clicks", "ad_spend", "conversions", "attributed_revenue"]
        records = clean[perf_cols].assign(source=source, ingestion_run_id=run_id).to_dict("records")
        conn.execute(insert(db.ad_performance), records)
    return run_id


def ingest_dataframe(raw: pd.DataFrame, source: str, filename: str | None = None, engine: Engine | None = None) -> dict:
    result = validate_performance(raw)
    run_id = store_validated(result, source, filename, engine)
    return {"ingestion_run_id": run_id, **result.summary(), "rejected_preview": result.rejected.head(20).to_dict("records")}


def ingest_upload(content: bytes, filename: str, engine: Engine | None = None) -> dict:
    return ingest_dataframe(read_upload(content, filename), source=f"upload:{Path(filename).suffix.lstrip('.')}",
                            filename=filename, engine=engine)


def fetch_from_retailer_api(retailer: str, start_date: str, end_date: str, client: httpx.Client | None = None) -> pd.DataFrame:
    """Pull paginated rows from the SIMULATED retailer API (served by backend/main.py)."""
    own_client = client is None
    client = client or httpx.Client(base_url=get_settings().api_base_url, timeout=30)
    rows, page = [], 1
    try:
        while True:
            resp = client.get(
                f"/simulated-retailers/{retailer.lower()}/v1/campaign-reports",
                params={"start_date": start_date, "end_date": end_date, "page": page, "page_size": 500},
                headers={"X-Api-Key": "simulated-demo-key"},
            )
            resp.raise_for_status()
            body = resp.json()
            rows.extend(body["data"])
            if not body["pagination"]["has_more"]:
                break
            page += 1
    finally:
        if own_client:
            client.close()
    from backend.retailer_api import normalize_retailer_payload

    return normalize_retailer_payload(retailer, pd.DataFrame(rows)) if rows else pd.DataFrame()


def ingest_from_retailer_api(retailer: str, start_date: str, end_date: str, client: httpx.Client | None = None,
                             engine: Engine | None = None) -> dict:
    raw = fetch_from_retailer_api(retailer, start_date, end_date, client)
    if raw.empty:
        return {"ingestion_run_id": None, "rows_received": 0, "rows_valid": 0, "rows_rejected": 0, "issues": {}}
    return ingest_dataframe(raw, source=f"simulated_api:{retailer.lower()}", engine=engine)


def load_seed_data(engine: Engine | None = None) -> dict:
    """Create schema, load the synthetic product catalog and performance data."""
    engine = engine or db.get_engine()
    db.metadata.create_all(engine)
    products = pd.read_csv(SEED_PRODUCTS)
    products["gross_margin_pct"] = products["gross_margin_pct"].astype(object).where(products["gross_margin_pct"].notna(), None)
    with engine.begin() as conn:
        conn.execute(delete(db.products).where(db.products.c.product_id.in_(products["product_id"].tolist())))
        conn.execute(insert(db.products), products.to_dict("records"))
    raw = pd.read_csv(SEED_PERFORMANCE, dtype=str, keep_default_na=False)
    return ingest_dataframe(raw, source="seed:synthetic_csv", filename=SEED_PERFORMANCE.name, engine=engine)


def main() -> None:
    parser = argparse.ArgumentParser(description="Load campaign data into the database")
    parser.add_argument("--seed", action="store_true", help="load bundled synthetic data")
    parser.add_argument("--file", type=Path, help="CSV or Excel file to ingest")
    args = parser.parse_args()
    db.init_db()
    if args.seed:
        out = load_seed_data()
    elif args.file:
        out = ingest_upload(args.file.read_bytes(), args.file.name)
    else:
        parser.error("use --seed or --file")
    out.pop("rejected_preview", None)
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
