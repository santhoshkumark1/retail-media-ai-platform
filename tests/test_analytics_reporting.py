import math

import numpy as np
import pytest
from openpyxl import load_workbook
from sqlalchemy import select, text

from backend import analytics
from backend.analytics import Filters
from database import db
from evaluations.reference import reference_answers
from workflows.reporting import build_weekly_report, run_and_log

REF = reference_answers()


def test_kpis_match_independent_reference():
    k = analytics.kpi_summary()
    assert k["roas"] == pytest.approx(REF["overall"]["roas"], rel=1e-4)
    assert k["ad_spend"] == pytest.approx(REF["overall"]["ad_spend"], rel=1e-6)


def test_retailer_comparison_sorted_and_correct():
    rc = analytics.retailer_comparison()
    assert list(rc["roas"]) == sorted(rc["roas"], reverse=True)
    for r in rc.itertuples():
        assert r.roas == pytest.approx(REF["retailer_roas"][r.retailer], rel=1e-4)
    assert rc["share_of_spend"].sum() == pytest.approx(1.0)


def test_underperformers_respect_threshold_and_min_spend():
    up = analytics.underperforming_campaigns(2.0, 1000)
    assert (up["roas"] < 2.0).all() and (up["ad_spend"] >= 1000).all()
    assert set(REF["roas_below_1"]) <= set(up["campaign_id"])


def test_filters_are_parameterized():
    # a value that would break naive string-built SQL just returns no rows
    assert analytics.load_performance(Filters(retailers=["Amazon' OR '1'='1"])).empty


def test_decline_decomposition_adds_up():
    res = analytics.performance_change(14)
    row = next(r for r in res["rows"] if r["campaign_id"] == "TGT-C005")
    lhs = math.log(row["roas_current"] / row["roas_previous"])
    rhs = (math.log(1 + row["cvr_change_pct"]) + math.log(1 + row["aov_change_pct"]) - math.log(1 + row["cpc_change_pct"]))
    assert lhs == pytest.approx(rhs, abs=2e-3)  # exact up to rounding of the reported values
    assert row["primary_roas_driver"] == "cpc"   # seeded story: CPC inflation


def test_seeded_decline_stories_detected():
    rows = {r["campaign_id"]: r for r in analytics.declining_campaigns(14)["rows"]}
    assert set(rows) == set(REF["declining_14d"])
    assert rows["WMT-C002"]["primary_roas_driver"] == "cvr"
    assert rows["AMZ-C003"]["primary_revenue_driver"] == "ctr"


def test_readonly_engine_blocks_writes():
    with pytest.raises(Exception):
        with db.get_engine(readonly=True).begin() as conn:
            conn.execute(text("DELETE FROM ad_performance"))
    with db.get_engine().connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM ad_performance")).scalar() > 0


def test_weekly_report_excel_and_numbers():
    r = build_weekly_report()
    assert r["week_end"] == REF["weekly"]["week_end"]
    assert r["kpis_current"]["roas"] == pytest.approx(REF["weekly"]["roas"], rel=1e-4)
    from backend.config import PROJECT_ROOT, get_settings
    path = get_settings().reports_dir / r["files"]["excel"].split("/")[-1]
    wb = load_workbook(path)
    assert {"Executive Summary", "KPIs", "Retailers", "Campaigns", "Underperformers", "Declining WoW",
            "Recommendations", "Data Notes"} <= set(wb.sheetnames)
    assert "No budget changes are made automatically" in r["executive_summary_md"]
    assert PROJECT_ROOT  # imported for path context


def test_run_and_log_records_success_and_failure():
    from datetime import date

    run_and_log("manual")
    with pytest.raises(RuntimeError):
        run_and_log("manual", week_end=date(2020, 1, 5))  # no data that week
    with db.get_engine().connect() as conn:
        statuses = [r.status for r in conn.execute(select(db.report_runs.c.status))]
    assert "success" in statuses and "failed" in statuses


def test_trend_weekly_buckets_start_monday():
    tr = analytics.trend(freq="W")
    assert all(np.datetime64(p, "D").astype(object).weekday() == 0 for p in tr["period"])
