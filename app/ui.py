"""Shared Streamlit helpers: import path, formatting, colors, filters."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from backend import analytics  # noqa: E402
from backend.analytics import Filters  # noqa: E402

# Fixed color per retailer (identity follows the entity, never its rank).
RETAILER_COLORS = {"Amazon": "#257de0", "Walmart": "#f47230", "Target": "#00b894"}
PLOT_LAYOUT = dict(
    template="plotly_white",
    margin=dict(l=10, r=10, t=40, b=10),
    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, title_text=""),
    hoverlabel=dict(bgcolor="white"),
)


def page_header(title: str, subtitle: str | None = None) -> None:
    st.set_page_config(page_title=f"{title} · Retail Media AI", page_icon="📊", layout="wide")
    st.title(title)
    if subtitle:
        st.caption(subtitle)
    st.info(
        "**Synthetic demo data.** Campaign figures are simulated (seeded generator) and retailer "
        "APIs are simulated locally. No real Amazon, Walmart or Target accounts are connected.",
        icon="ℹ️",
    )


def money(v, decimals: int = 0) -> str:
    return "n/a" if v is None or pd.isna(v) else f"${v:,.{decimals}f}"


def money_compact(v) -> str:
    if v is None or pd.isna(v):
        return "n/a"
    sign, a = ("-" if v < 0 else ""), abs(v)
    return f"{sign}${a / 1e6:.2f}M" if a >= 1e6 else f"{sign}${a / 1e3:.1f}K" if a >= 1e4 else f"{sign}${a:,.0f}"


def fmt_num(v) -> str:
    """Readable number for metric chips: 13,660 / 6.09 / 0.0737 (never scientific notation)."""
    if not isinstance(v, (int, float)) or pd.isna(v):
        return str(v)
    a = abs(v)
    return f"{v:,.0f}" if a >= 1000 else f"{v:.2f}" if a >= 1 else f"{v:.4f}"


def pct(v, decimals: int = 2) -> str:
    return "n/a" if v is None or pd.isna(v) else f"{v * 100:.{decimals}f}%"


def num(v, decimals: int = 2) -> str:
    return "n/a" if v is None or pd.isna(v) else f"{v:,.{decimals}f}"


@st.cache_data(ttl=60, show_spinner=False)
def coverage() -> dict:
    return analytics.data_coverage()


def sidebar_filters() -> Filters:
    cov = coverage()
    if not cov.get("rows"):
        st.warning("No data loaded. Run `python -m backend.ingestion --seed` or upload a file.")
        st.stop()
    perf = load_dims()
    st.sidebar.header("Filters")
    start, end = pd.to_datetime(cov["start_date"]).date(), pd.to_datetime(cov["end_date"]).date()
    picked = st.sidebar.date_input("Date range", value=(start, end), min_value=start, max_value=end)
    d0, d1 = (picked if isinstance(picked, tuple) and len(picked) == 2 else (start, end))
    retailers = st.sidebar.multiselect("Retailer", cov["retailers"], default=cov["retailers"])
    ctypes = st.sidebar.multiselect("Campaign type", sorted(perf["campaign_type"].dropna().unique()))
    cats = st.sidebar.multiselect("Category", sorted(perf["category"].dropna().unique()))
    return Filters(start_date=d0, end_date=d1, retailers=retailers or cov["retailers"],
                   campaign_types=ctypes, categories=cats)


@st.cache_data(ttl=60, show_spinner=False)
def load_dims() -> pd.DataFrame:
    df = analytics.load_performance()
    return df[["campaign_id", "retailer", "campaign_type", "category"]].drop_duplicates()
