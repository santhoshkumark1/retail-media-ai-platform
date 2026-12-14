"""Database engines and schema.

Two engines:
  * write engine     -> ingestion, recommendation approvals, logs
  * read-only engine -> every query issued on behalf of the AI layer (MCP tools)

Read-only is enforced twice on PostgreSQL: a dedicated role with SELECT-only grants
(see database/init/01_roles.sql) AND `default_transaction_read_only=on` on the session.
On SQLite (used by unit tests) the file is opened with `mode=ro`.
"""
from __future__ import annotations

import sqlite3
from functools import lru_cache

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    func,
)
from sqlalchemy.engine import Engine, make_url

from backend.config import get_settings

metadata = MetaData()

products = Table(
    "products",
    metadata,
    Column("product_id", String(32), primary_key=True),
    Column("product", String(200), nullable=False),
    Column("category", String(100)),
    Column("avg_price", Float),
    Column("gross_margin_pct", Float),  # NULL = cost data unavailable -> no profitability
)

campaigns = Table(
    "campaigns",
    metadata,
    Column("campaign_id", String(32), primary_key=True),
    Column("campaign_name", String(300)),
    Column("retailer", String(32), nullable=False),
    Column("product_id", String(32)),
    Column("campaign_type", String(64)),
)

ad_performance = Table(
    "ad_performance",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("campaign_id", String(32), nullable=False, index=True),
    Column("date", Date, nullable=False, index=True),
    Column("impressions", Integer, nullable=False),
    Column("clicks", Integer, nullable=False),
    Column("ad_spend", Float, nullable=False),
    Column("conversions", Integer, nullable=False),
    Column("attributed_revenue", Float, nullable=False),
    Column("source", String(64)),
    Column("ingestion_run_id", Integer),
    UniqueConstraint("campaign_id", "date", name="uq_perf_campaign_date"),
)

ingestion_runs = Table(
    "ingestion_runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("started_at", DateTime, server_default=func.now()),
    Column("source", String(64)),
    Column("filename", String(300)),
    Column("rows_received", Integer),
    Column("rows_loaded", Integer),
    Column("rows_rejected", Integer),
    Column("issues_json", Text),
    Column("status", String(32)),
)

recommendations = Table(
    "recommendations",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("created_at", DateTime, server_default=func.now()),
    Column("campaign_id", String(32)),
    Column("action_type", String(64)),
    Column("proposed_change", Text),
    Column("rationale", Text),
    Column("supporting_metrics_json", Text),
    Column("source_question", Text),
    Column("agent_mode", String(32)),
    Column("status", String(16), nullable=False, default="pending"),  # pending|approved|rejected
    Column("reviewer", String(100)),
    Column("reviewed_at", DateTime),
    Column("review_note", Text),
)

llm_calls = Table(
    "llm_calls",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ts", DateTime, server_default=func.now()),
    Column("request_id", String(64), index=True),
    Column("mode", String(16)),
    Column("model", String(64)),
    Column("input_tokens", Integer),  # measured (from API usage) - NULL in offline mode
    Column("output_tokens", Integer),  # measured
    Column("estimated_cost_usd", Float),  # ESTIMATE from public list prices
    Column("latency_ms", Float),  # measured wall clock
    Column("status", String(16)),
    Column("error", Text),
)

tool_calls = Table(
    "tool_calls",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ts", DateTime, server_default=func.now()),
    Column("request_id", String(64), index=True),
    Column("tool_name", String(100)),
    Column("args_json", Text),
    Column("latency_ms", Float),
    Column("status", String(16)),
    Column("error", Text),
)

report_runs = Table(
    "report_runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ts", DateTime, server_default=func.now()),
    Column("trigger", String(16)),  # manual|scheduled|api
    Column("period_start", Date),
    Column("period_end", Date),
    Column("file_path", Text),
    Column("status", String(16)),
    Column("error", Text),
)


def _sqlite_readonly_engine(url: str) -> Engine:
    path = make_url(url).database
    return create_engine(
        "sqlite://",
        creator=lambda: sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False),
    )


@lru_cache(maxsize=8)
def _engine(url: str, readonly: bool) -> Engine:
    if url.startswith("sqlite"):
        return _sqlite_readonly_engine(url) if readonly else create_engine(url)
    connect_args = {"options": "-c default_transaction_read_only=on"} if readonly else {}
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


def get_engine(readonly: bool = False) -> Engine:
    s = get_settings()
    url = (s.readonly_database_url or s.database_url) if readonly else s.database_url
    return _engine(url, readonly)


def init_db() -> None:
    """Create tables if they do not exist (idempotent)."""
    metadata.create_all(get_engine())


if __name__ == "__main__":
    init_db()
    print("Schema created / verified.")
