"""Test setup: an isolated SQLite database seeded with the synthetic dataset.

Unit/integration tests run hermetically on SQLite (fast, no services needed). CI additionally
runs the same suite against PostgreSQL by setting TEST_DATABASE_URL / TEST_READONLY_DATABASE_URL.
Environment variables are set BEFORE any project import so the MCP subprocess inherits them too.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_tmp = Path(tempfile.mkdtemp(prefix="retail_media_tests_"))
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", f"sqlite:///{_tmp / 'test.db'}")
os.environ["READONLY_DATABASE_URL"] = os.getenv("TEST_READONLY_DATABASE_URL", os.environ["DATABASE_URL"])
os.environ["REPORTS_DIR"] = str(_tmp / "reports")
os.environ["LOGS_DIR"] = str(_tmp / "logs")
os.environ["AGENT_MODE"] = "offline"
# Tests must never call a real LLM: blank keys (an empty value also stops .env from filling them in later).
for _key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENAI_MODEL"):
    os.environ[_key] = ""
os.environ["LLM_PROVIDER"] = "anthropic"

import pytest  # noqa: E402

from backend.ingestion import load_seed_data  # noqa: E402
from database import db  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def seeded_db():
    engine = db.get_engine()
    if not os.getenv("TEST_DATABASE_URL"):
        db.metadata.drop_all(engine)
    else:  # shared Postgres in CI: start from empty tables
        with engine.begin() as conn:
            for t in reversed(db.metadata.sorted_tables):
                if engine.dialect.has_table(conn, t.name):
                    conn.execute(t.delete())
    db.metadata.create_all(engine)
    load_seed_data(engine)
    yield engine


@pytest.fixture
def messy_csv_bytes() -> bytes:
    return (ROOT / "data" / "sample_uploads" / "messy_campaign_export.csv").read_bytes()
