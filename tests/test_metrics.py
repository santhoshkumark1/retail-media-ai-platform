import math

import pandas as pd
import pytest

from backend.metrics import aggregate, safe_div


def _rows():
    return pd.DataFrame([
        # campaign A: two days with very different spend
        {"campaign_id": "A", "impressions": 1000, "clicks": 10, "ad_spend": 10.0, "conversions": 1, "attributed_revenue": 100.0,
         "gross_margin_pct": 0.5},
        {"campaign_id": "A", "impressions": 9000, "clicks": 90, "ad_spend": 90.0, "conversions": 9, "attributed_revenue": 90.0,
         "gross_margin_pct": 0.5},
        # campaign B: no cost data
        {"campaign_id": "B", "impressions": 500, "clicks": 0, "ad_spend": 0.0, "conversions": 0, "attributed_revenue": 0.0,
         "gross_margin_pct": None},
    ])


def test_safe_div_scalars():
    assert safe_div(10, 4) == 2.5
    assert safe_div(1, 0) is None
    assert safe_div(None, 3) is None


def test_ratio_of_sums_not_mean_of_ratios():
    a = aggregate(_rows()[_rows().campaign_id == "A"]).iloc[0]
    assert a["roas"] == pytest.approx(190 / 100)          # 1.9
    assert a["roas"] != pytest.approx((10 + 1) / 2)       # mean of daily ROAS would be 5.5


def test_all_core_metrics():
    a = aggregate(_rows()[_rows().campaign_id == "A"]).iloc[0]
    assert a["ctr"] == pytest.approx(100 / 10000)
    assert a["cpc"] == pytest.approx(100 / 100)
    assert a["cvr"] == pytest.approx(10 / 100)
    assert a["acos"] == pytest.approx(100 / 190)
    assert a["cpa"] == pytest.approx(10)
    assert a["aov"] == pytest.approx(19)


def test_zero_denominators_are_nan_not_inf():
    b = aggregate(_rows()[_rows().campaign_id == "B"]).iloc[0]
    for col in ["cpc", "cvr", "roas", "acos", "cpa", "aov"]:
        assert math.isnan(b[col])


def test_profit_only_where_cost_data_exists():
    by = aggregate(_rows(), ["campaign_id"]).set_index("campaign_id")
    assert by.loc["A", "campaign_profit"] == pytest.approx(190 * 0.5 - 100)
    assert math.isnan(by.loc["B", "campaign_profit"])
    total = aggregate(_rows()).iloc[0]
    assert total["campaign_profit"] == pytest.approx(-5)
    assert total["profit_coverage_pct"] == pytest.approx(1.0)  # B has zero spend


def test_profit_coverage_partial():
    df = _rows()
    df.loc[2, ["clicks", "ad_spend"]] = [5, 100.0]
    total = aggregate(df).iloc[0]
    assert total["profit_coverage_pct"] == pytest.approx(100 / 200)
