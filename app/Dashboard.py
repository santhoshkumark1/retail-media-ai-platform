"""Campaign performance dashboard (Streamlit entry point).

Run:  streamlit run app/Dashboard.py
"""
from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from ui import (  # noqa: I001
    ACCENT,
    ACCENT_2,
    MUTED,
    PLOT_LAYOUT,
    RETAILER_COLORS,
    kpi_cards,
    money,
    money_compact,
    num,
    page_header,
    pct,
    section,
    sidebar_filters,
)

from backend import analytics
from backend.config import get_settings

page_header("Retail Media Performance", "Campaign reporting across Amazon, Walmart and Target, from raw exports to decisions.",
            eyebrow="Command center · Dashboard")
f = sidebar_filters()
settings = get_settings()

kpi = analytics.kpi_summary(f)
if not kpi:
    st.warning("No rows match the current filters.")
    st.stop()


def rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{alpha})"


# ---- KPI cards with weekly sparklines and last-week change ---------------------
wk = analytics.trend(f, freq="W")


def wow(col: str, higher_is_better: bool = True) -> tuple[str, str]:
    if len(wk) < 2 or not wk[col].iloc[-2]:
        return "", ""
    ch = wk[col].iloc[-1] / wk[col].iloc[-2] - 1
    good = (ch >= 0) == higher_is_better
    return f"{'▲' if ch >= 0 else '▼'} {abs(ch) * 100:.1f}% vs prior week", "up" if good else "down"


def card(label, value, col, color, higher_is_better=True):
    sub, trend = wow(col, higher_is_better)
    return {"label": label, "value": value, "sub": sub, "trend": trend, "color": color, "spark": wk[col].tolist()}


kpi_cards([
    {**card("Ad spend", money_compact(kpi["ad_spend"]), "ad_spend", "#8e98c9"), "trend": ""},  # spend: neutral
    card("Attributed revenue", money_compact(kpi["attributed_revenue"]), "attributed_revenue", ACCENT),
    card("ROAS", num(kpi["roas"]) + "x", "roas", ACCENT_2),
    card("ACoS", pct(kpi["acos"], 1), "acos", "#d98a9e", higher_is_better=False),
    card("CTR", pct(kpi["ctr"]), "ctr", "#6f8fd6"),
    card("CPC", money(kpi["cpc"], 2), "cpc", "#d9a55b", higher_is_better=False),
    card("Conversion rate", pct(kpi["cvr"]), "cvr", "#5bb89a"),
    {"label": "Campaign profit*", "value": money_compact(kpi.get("campaign_profit")), "color": "#e9d8b4",
     "sub": f"{pct(kpi.get('profit_coverage_pct'), 0)} of spend has cost data"},
])
st.caption(
    f"{kpi['campaigns']} campaigns · {kpi['start_date']} to {kpi['end_date']} · sparklines show complete weeks · "
    "*Profit = revenue × gross margin − spend, computed only where product cost data exists."
)

# ---- Trends ----------------------------------------------------------------
section("Weekly trend", "Complete Monday-Sunday weeks only; a partial final week is excluded so it does not read as a drop.")
tr = analytics.trend(f, freq="W", by="retailer")
c1, c2 = st.columns(2)
fig = go.Figure()
for r in sorted(tr["retailer"].unique()):
    d = tr[tr["retailer"] == r]
    col = RETAILER_COLORS.get(r, ACCENT)
    fig.add_trace(go.Scatter(x=d["period"], y=d["attributed_revenue"], name=r, mode="lines", stackgroup="rev",
                             line=dict(color=col, width=2, shape="spline"), fillcolor=rgba(col, 0.28),
                             hovertemplate="%{x|%b %d}: $%{y:,.0f}<extra>" + r + "</extra>"))
fig.update_layout(**PLOT_LAYOUT, title="Attributed revenue by week (stacked)", hovermode="x unified")
fig.update_yaxes(tickprefix="$", tickformat="~s")
c1.plotly_chart(fig, width="stretch")

fig = go.Figure()
fig.add_hrect(y0=0, y1=settings.roas_threshold, fillcolor="rgba(217,112,127,0.08)", line_width=0)
fig.add_hline(y=settings.roas_threshold, line_dash="dot", line_color="#d9707f",
              annotation_text=f"Review below {settings.roas_threshold:.1f}x", annotation_position="bottom left",
              annotation_font_color="#e39aa5")
for r in sorted(tr["retailer"].unique()):
    d = tr[tr["retailer"] == r]
    col = RETAILER_COLORS.get(r, ACCENT)
    fig.add_trace(go.Scatter(x=d["period"], y=d["roas"], name=r, mode="lines+markers",
                             line=dict(color=col, width=2.5, shape="spline"),
                             marker=dict(size=7, color="#0a0e1a", line=dict(color=col, width=2)),
                             hovertemplate="%{x|%b %d}: %{y:.2f}x<extra>" + r + "</extra>"))
fig.update_layout(**PLOT_LAYOUT, title="ROAS by week", hovermode="x unified")
fig.update_yaxes(ticksuffix="x", rangemode="tozero")
c2.plotly_chart(fig, width="stretch")

# ---- Retailer comparison ---------------------------------------------------
section("Retailer comparison", "Where the money goes and what it returns.")
rc = analytics.retailer_comparison(f)
c1, c2, c3 = st.columns([1, 1.25, 1.25])
fig = go.Figure(go.Pie(labels=rc["retailer"], values=rc["ad_spend"], hole=0.68, sort=False,
                       marker=dict(colors=[RETAILER_COLORS.get(r, ACCENT) for r in rc["retailer"]],
                                   line=dict(color="#0a0e1a", width=3)),
                       textinfo="percent", textfont=dict(color="#0a0e1a", size=12),
                       hovertemplate="%{label}: $%{value:,.0f}<extra></extra>"))
fig.update_layout(**PLOT_LAYOUT, title="Share of ad spend", showlegend=True,
                  annotations=[dict(text=f"<b>{money_compact(rc['ad_spend'].sum())}</b><br><span style='font-size:11px;"
                                         f"color:{MUTED}'>total spend</span>", showarrow=False,
                                    font=dict(size=18, color="#e6e9f2", family="JetBrains Mono, monospace"))])
c1.plotly_chart(fig, width="stretch")

fig = go.Figure()
fig.add_bar(x=rc["retailer"], y=rc["ad_spend"], name="Ad spend", marker=dict(color="rgba(139,147,167,0.45)",
            line=dict(color="#8b93a7", width=1)), hovertemplate="%{x} spend: $%{y:,.0f}<extra></extra>")
fig.add_bar(x=rc["retailer"], y=rc["attributed_revenue"], name="Revenue",
            marker=dict(color=[RETAILER_COLORS.get(r, ACCENT) for r in rc["retailer"]]),
            hovertemplate="%{x} revenue: $%{y:,.0f}<extra></extra>")
fig.update_layout(**PLOT_LAYOUT, title="Spend vs revenue", barmode="group", bargap=0.35, bargroupgap=0.08)
fig.update_yaxes(tickprefix="$", tickformat="~s")
c2.plotly_chart(fig, width="stretch")

rs = rc.sort_values("roas")
fig = go.Figure(go.Bar(x=rs["roas"], y=rs["retailer"], orientation="h",
                       marker=dict(color=[RETAILER_COLORS.get(r, ACCENT) for r in rs["retailer"]]),
                       text=rs["roas"].map(lambda v: f"{v:.2f}x"), textposition="outside",
                       textfont=dict(family="JetBrains Mono, monospace", color="#e6e9f2"),
                       hovertemplate="%{y}: %{x:.2f}x<extra></extra>"))
fig.add_vline(x=settings.roas_threshold, line_dash="dot", line_color="#d9707f",
              annotation_text=f"{settings.roas_threshold:.1f}x", annotation_font_color="#e39aa5")
fig.update_layout(**PLOT_LAYOUT, title="ROAS by retailer", showlegend=False, bargap=0.45)
fig.update_xaxes(ticksuffix="x", range=[0, rs["roas"].max() * 1.25])
c3.plotly_chart(fig, width="stretch")
st.dataframe(
    rc[["retailer", "campaigns", "ad_spend", "attributed_revenue", "roas", "acos", "ctr", "cpc", "cvr",
        "campaign_profit", "share_of_spend"]],
    hide_index=True, width="stretch",
    column_config={
        "ad_spend": st.column_config.NumberColumn("Spend", format="dollar"),
        "attributed_revenue": st.column_config.NumberColumn("Revenue", format="dollar"),
        "roas": st.column_config.NumberColumn("ROAS", format="%.2fx"),
        "acos": st.column_config.NumberColumn("ACoS", format="percent"),
        "ctr": st.column_config.NumberColumn("CTR", format="percent"),
        "cpc": st.column_config.NumberColumn("CPC", format="dollar"),
        "cvr": st.column_config.NumberColumn("CVR", format="percent"),
        "campaign_profit": st.column_config.NumberColumn("Profit*", format="dollar"),
        "share_of_spend": st.column_config.NumberColumn("Share of spend", format="percent"),
    },
)

# ---- Campaign map ----------------------------------------------------------
section("Campaign map", "Every campaign by spend and ROAS; bubble size = revenue. Bottom-right is where budget leaks.")
cm = analytics.campaign_metrics(f)
fig = px.scatter(cm, x="ad_spend", y="roas", size="attributed_revenue", color="retailer", size_max=42,
                 color_discrete_map=RETAILER_COLORS, hover_name="campaign_id",
                 hover_data={"campaign_name": True, "ad_spend": ":$,.0f", "roas": ":.2f", "attributed_revenue": ":$,.0f",
                             "retailer": False},
                 labels={"ad_spend": "Ad spend", "roas": "ROAS (x)", "attributed_revenue": "Revenue"})
fig.update_traces(marker=dict(opacity=0.8, line=dict(color="#0a0e1a", width=1.5)))
fig.add_hrect(y0=0, y1=settings.roas_threshold, fillcolor="rgba(217,112,127,0.07)", line_width=0)
fig.add_hline(y=settings.roas_threshold, line_dash="dot", line_color="#d9707f")
xmax, ymax = cm["ad_spend"].max(), cm["roas"].max()
for x, y, text, col in [(xmax * 1.06, ymax * 1.05, "SCALE · high spend, high return", "#5bb89a"),
                        (xmax * 1.06, settings.roas_threshold * 0.1, "FIX · high spend, low return", "#e39aa5")]:
    fig.add_annotation(x=x, y=y, text=text, showarrow=False, xanchor="right", font=dict(color=col, size=11))
for _, r in cm.nsmallest(3, "roas").iterrows():
    fig.add_annotation(x=r["ad_spend"], y=r["roas"], text=r["campaign_id"], showarrow=True, arrowcolor="#e39aa5",
                       ax=-44 if r["ad_spend"] > xmax * 0.6 else 30, ay=-30,
                       font=dict(color="#f0d5da", size=11, family="JetBrains Mono, monospace"))
fig.update_layout(**PLOT_LAYOUT, height=440)
fig.update_xaxes(tickprefix="$", tickformat="~s", range=[-xmax * 0.02, xmax * 1.12])
fig.update_yaxes(ticksuffix="x", range=[0, ymax * 1.12])
st.plotly_chart(fig, width="stretch")

# ---- Campaign watchlists ---------------------------------------------------
section("Campaigns needing attention")
t1, t2, t3 = st.tabs(["Underperforming (low ROAS)", "Declining (last 14 days)", "All campaigns"])
with t1:
    up = analytics.underperforming_campaigns(settings.roas_threshold, settings.min_spend_for_review, f)
    st.caption(f"ROAS below {settings.roas_threshold:.1f}x with at least {money(settings.min_spend_for_review)} spend.")
    st.dataframe(up[["campaign_id", "campaign_name", "retailer", "ad_spend", "attributed_revenue", "roas", "acos",
                     "campaign_profit"]], hide_index=True, width="stretch",
                 column_config={"roas": st.column_config.NumberColumn("ROAS", format="%.2fx"),
                                "ad_spend": st.column_config.NumberColumn("Spend", format="dollar"),
                                "attributed_revenue": st.column_config.NumberColumn("Revenue", format="dollar"),
                                "acos": st.column_config.NumberColumn("ACoS", format="percent"),
                                "campaign_profit": st.column_config.NumberColumn("Profit*", format="dollar")})
with t2:
    dc = analytics.declining_campaigns(14, filters=f, end_date=f.end_date)
    st.caption(f"ROAS or revenue down ≥20% · {dc.get('current_period', {}).get('start')} → "
               f"{dc.get('current_period', {}).get('end')} vs previous 14 days.")
    if dc.get("rows"):
        import pandas as pd
        d = pd.DataFrame(dc["rows"])
        st.dataframe(d[["campaign_id", "retailer", "roas_previous", "roas_current", "roas_change_pct",
                        "revenue_change_pct", "ctr_change_pct", "cvr_change_pct", "cpc_change_pct",
                        "primary_roas_driver", "primary_revenue_driver"]], hide_index=True, width="stretch",
                     column_config={c: st.column_config.NumberColumn(format="percent") for c in
                                    ["roas_change_pct", "revenue_change_pct", "ctr_change_pct", "cvr_change_pct",
                                     "cpc_change_pct"]})
    else:
        st.success("No campaigns declined by 20% or more.")
with t3:
    st.dataframe(cm.drop(columns=["profit_coverage_pct"], errors="ignore"), hide_index=True, width="stretch")
    st.download_button("Download CSV", cm.to_csv(index=False), "campaign_metrics.csv", "text/csv")
