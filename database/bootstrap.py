"""Container / first-run bootstrap: create schema and load the synthetic seed data if the DB is empty."""
from sqlalchemy import func, select

from backend.ingestion import load_seed_data
from database import db

if __name__ == "__main__":
    db.init_db()
    with db.get_engine().connect() as conn:
        rows = conn.execute(select(func.count()).select_from(db.ad_performance)).scalar()
    if rows:
        print(f"Database already has {rows:,} performance rows; skipping seed.")
    else:
        out = load_seed_data()
        print(f"Seeded SYNTHETIC data: {out['rows_valid']:,} rows loaded, {out['rows_rejected']} rejected.")
