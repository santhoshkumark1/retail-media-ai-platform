"""Shared Streamlit helpers: import path, formatting, colors, filters."""
from __future__ import annotations

import base64
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
import plotly.io as pio  # noqa: E402
import streamlit as st  # noqa: E402

from backend import analytics  # noqa: E402
from backend.analytics import Filters  # noqa: E402

# Fixed color per retailer (identity follows the entity, never its rank). Tuned for the dark theme.
RETAILER_COLORS = {"Amazon": "#6f8fd6", "Walmart": "#d9a55b", "Target": "#5bb89a"}
ACCENT, ACCENT_2, MUTED, GRID = "#c9a96e", "#9fb4d9", "#8b93a7", "rgba(255,255,255,0.06)"
STATIC = Path(__file__).resolve().parent / "static"

# A small Plotly template layered on plotly_dark, so every chart (px or go) gets the same fonts and title style.
pio.templates["signal"] = go.layout.Template(layout=dict(
    title=dict(font=dict(family="Space Grotesk, Inter, sans-serif", size=15, color="#e6e9f2"), x=0.01, xanchor="left",
               y=0.97, yanchor="top", yref="container"),
    colorway=["#6f8fd6", "#d9a55b", "#5bb89a", "#c9a96e", "#9fb4d9", "#d9707f"],
))
PLOT_LAYOUT = dict(
    template="plotly_dark+signal",
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
    font=dict(family="Inter, sans-serif", color="#aab2c5", size=12),
    # Title sits at the very top; the legend gets its own row underneath it, left-aligned so it is never clipped.
    margin=dict(l=10, r=16, t=84, b=10),
    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, title_text="", bgcolor="rgba(0,0,0,0)"),
    hoverlabel=dict(bgcolor="#141b2e", bordercolor="#2a3352", font=dict(color="#e6e9f2")),
    xaxis=dict(gridcolor=GRID, zeroline=False, linecolor=GRID),
    yaxis=dict(gridcolor=GRID, zeroline=False, linecolor=GRID),
)

_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;600&display=swap');
:root { --accent:#c9a96e; --accent2:#9fb4d9; --panel:#11182b; --panel2:#141b2e; --line:rgba(255,255,255,.08);
        --muted:#8b93a7; --text:#e6e9f2; --good:#5bb89a; --bad:#d9707f; }
[data-testid="stAppViewContainer"] {
  background:
    radial-gradient(1200px 500px at 15% -10%, rgba(201,169,110,.16), transparent 60%),
    radial-gradient(900px 420px at 95% 0%, rgba(159,180,217,.10), transparent 60%),
    #0a0e1a;
}
[data-testid="stHeader"] { background: transparent; }
[data-testid="stSidebar"] { border-right: 1px solid var(--line); }
.block-container { padding-top: 2.2rem; max-width: 1400px; }

/* hero */
.hero { position:relative; padding:28px 30px 24px; border-radius:20px; margin-bottom:22px; overflow:hidden;
  background: linear-gradient(135deg, rgba(201,169,110,.20), rgba(159,180,217,.06) 55%, rgba(20,27,46,.6));
  border:1px solid rgba(201,169,110,.28); box-shadow: 0 20px 60px -30px rgba(201,169,110,.55); }
.hero:after { content:""; position:absolute; inset:0; pointer-events:none;
  background-image: linear-gradient(var(--line) 1px, transparent 1px), linear-gradient(90deg, var(--line) 1px, transparent 1px);
  background-size: 28px 28px; mask-image: linear-gradient(90deg, transparent 35%, #000 100%); opacity:.55; }
.hero .eyebrow { font: 600 11px/1 Inter, sans-serif; letter-spacing:.18em; text-transform:uppercase; color:var(--accent2); }
.hero h1 { font-family:'Space Grotesk', sans-serif !important; font-size:2.4rem !important; font-weight:700 !important;
  margin:.35rem 0 .2rem !important; padding:0 !important; line-height:1.1 !important;
  background: linear-gradient(90deg, #fff 10%, #e9d8b4 55%, #c9a96e);
  -webkit-background-clip:text; background-clip:text; color:transparent; }
.hero p { color:#b7bfd3; margin:0 0 14px; font-size:.98rem; }
.pills { display:flex; flex-wrap:wrap; gap:8px; position:relative; z-index:1; }
.pill { font:500 12px/1 Inter, sans-serif; padding:7px 11px; border-radius:999px; border:1px solid var(--line);
  background: rgba(10,14,26,.55); color:#cfd5e4; display:inline-flex; align-items:center; gap:7px; }
.pill .dot { width:7px; height:7px; border-radius:50%; background:var(--good); box-shadow:0 0 10px var(--good); }
.pill.warn .dot { background:#e2b65c; box-shadow:0 0 10px #e2b65c; }

/* KPI cards */
.kpis { display:grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap:14px; margin: 4px 0 10px; }
@media (max-width: 900px) { .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.kpi { position:relative; padding:16px 16px 12px; border-radius:16px; background: linear-gradient(180deg, var(--panel2), var(--panel));
  border:1px solid var(--line); overflow:hidden; transition: transform .15s ease, border-color .15s ease; }
.kpi:hover { transform: translateY(-2px); border-color: rgba(201,169,110,.45); }
.kpi:before { content:""; position:absolute; left:0; top:0; right:0; height:2px; background: var(--c, var(--accent)); opacity:.9; }
.kpi .label { font:600 11px/1.2 Inter, sans-serif; letter-spacing:.08em; text-transform:uppercase; color:var(--muted); }
.kpi .value { font:600 1.65rem/1.15 'JetBrains Mono', ui-monospace, monospace; color:var(--text); margin:8px 0 2px; white-space:nowrap; }
.kpi .sub { font:500 12px/1.3 Inter, sans-serif; color:var(--muted); min-height:16px; }
.kpi .sub.up { color: var(--good); } .kpi .sub.down { color: var(--bad); }
.kpi img.spark { display:block; margin-top:8px; width:100%; height:34px; }

/* section titles */
.section { display:flex; align-items:baseline; gap:12px; margin: 30px 0 6px; }
.section h3 { font-family:'Space Grotesk', sans-serif; font-size:1.3rem; margin:0; padding:0; color:var(--text); }
.section span { color: var(--muted); font-size:.85rem; }
.section:before { content:""; width:4px; height:18px; border-radius:2px; align-self:center;
  background: linear-gradient(180deg, var(--accent), var(--accent2)); }

/* built-in widgets */
[data-testid="stMetric"] { background: linear-gradient(180deg, var(--panel2), var(--panel)); border:1px solid var(--line);
  border-radius:16px; padding:14px 16px; }
[data-testid="stMetricValue"] { font-family:'JetBrains Mono', monospace; }
[data-testid="stPlotlyChart"] { background: linear-gradient(180deg, rgba(20,27,46,.75), rgba(17,24,43,.75));
  border:1px solid var(--line); border-radius:16px; padding:6px 10px; }
[data-testid="stDataFrame"] { border:1px solid var(--line); border-radius:14px; overflow:hidden; }
[data-testid="stTabs"] button[role="tab"] { font-weight:600; }
[data-testid="stExpander"] details { border-radius:14px; border:1px solid var(--line); background: var(--panel); }
[data-testid="stAlert"] { border-radius:14px; }
.stButton button[kind="primary"], .stFormSubmitButton button[kind="primary"] {
  background: linear-gradient(90deg, var(--accent), #a8854c); border:0; color:#15110a !important;
  box-shadow: 0 8px 24px -10px rgba(201,169,110,.8); }
.stButton button[kind="secondary"] { border-radius:12px; border:1px solid var(--line); background: var(--panel); }
.stButton button[kind="secondary"]:hover { border-color: var(--accent); color:#fff; }
</style>
"""


def page_header(title: str, subtitle: str | None = None, eyebrow: str = "Retail Media AI") -> None:
    """Page config, theme CSS, logo, and a hero banner that always carries the synthetic-data label."""
    st.set_page_config(page_title=f"{title} · Retail Media AI", page_icon=str(STATIC / "mark.svg"), layout="wide")
    st.logo(str(STATIC / "logo.svg"), icon_image=str(STATIC / "mark.svg"), size="large")
    st.html(_CSS)
    st.html(f"""
    <div class="hero">
      <div class="eyebrow">{eyebrow}</div>
      <h1>{title}</h1>
      {f"<p>{subtitle}</p>" if subtitle else ""}
      <div class="pills">
        <span class="pill warn"><span class="dot"></span>Synthetic demo data (seeded generator)</span>
        <span class="pill warn"><span class="dot"></span>Retailer APIs simulated locally · no real accounts connected</span>
        <span class="pill"><span class="dot"></span>AI is read-only · budget changes need human approval</span>
      </div>
    </div>""")


def section(title: str, note: str | None = None) -> None:
    st.html(f'<div class="section"><h3>{title}</h3>{f"<span>{note}</span>" if note else ""}</div>')


def sparkline(values, color: str = ACCENT, width: int = 200, height: int = 34) -> str:
    """Tiny inline SVG area chart; empty string when there is not enough data."""
    vals = [float(v) for v in values if v is not None and not pd.isna(v)]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    rng = (hi - lo) or 1.0
    pts = [(i * width / (len(vals) - 1), height - 3 - (v - lo) / rng * (height - 6)) for i, v in enumerate(vals)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    gid = f"sg{abs(hash((color, line))) % 10**8}"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" preserveAspectRatio="none">'
            f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{color}" stop-opacity=".35"/>'
            f'<stop offset="1" stop-color="{color}" stop-opacity="0"/></linearGradient></defs>'
            f'<polygon points="0,{height} {line} {width},{height}" fill="url(#{gid})"/>'
            f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="1.8" stroke-linejoin="round"/>'
            f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="2.6" fill="{color}"/></svg>')
    # st.html sanitizes inline <svg>, so embed it as an image instead.
    return f'<img class="spark" alt="" src="data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}">'


def kpi_cards(cards: list[dict]) -> None:
    """cards: [{label, value, sub?, trend?('up'|'down'), color?, spark?: list[float]}]"""
    html = []
    for c in cards:
        cls = f"sub {c.get('trend', '')}".strip()
        html.append(
            f'<div class="kpi" style="--c:{c.get("color", ACCENT)}"><div class="label">{c["label"]}</div>'
            f'<div class="value">{c["value"]}</div><div class="{cls}">{c.get("sub", "")}</div>'
            f'{sparkline(c.get("spark", []), c.get("color", ACCENT))}</div>')
    st.html(f'<div class="kpis">{"".join(html)}</div>')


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
    st.sidebar.markdown("#### Filters")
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
