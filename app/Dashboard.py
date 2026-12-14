"""Campaign performance dashboard (Streamlit entry point).

Run:  streamlit run app/Dashboard.py
"""
from __future__ import annotations

import plotly.express as px
import streamlit as st
from ui import PLOT_LAYOUT, RETAILER_COLORS, money, money_compact, num, page_header, pct, sidebar_filters  # noqa: I001

from backend import analytics
from backend.config import get_settings

page_header("Retail Media Performance", "Campaign reporting across Amazon, Walmart and Target")
f = sidebar_filters()
settings = get_settings()

kpi = analytics.kpi_summary(f)
if not kpi:
    st.warning("No rows match the current filters.")
    st.stop()

# ---- KPI row -------------------------------------------------------------
cols = st.columns(8)
cols[0].metric("Ad spend", money_compact(kpi["ad_spend"]))
cols[1].metric("Attributed revenue", money_compact(kpi["attributed_revenue"]))
cols[2].metric("ROAS", num(kpi["roas"]) + "x")
cols[3].metric("ACoS", pct(kpi["acos"], 1))
cols[4].metric("CTR", pct(kpi["ctr"]))
cols[5].metric("CPC", money(kpi["cpc"], 2))
cols[6].metric("Conversion rate", pct(kpi["cvr"]))
cols[7].metric("Campaign profit*", money_compact(kpi.get("campaign_profit")))
st.caption(
    f"{kpi['campaigns']} campaigns · {kpi['start_date']} to {kpi['end_date']} · "
    f"*Profit = revenue × gross margin − spend, computed only where product cost data exists "
    f"({pct(kpi.get('profit_coverage_pct'), 0)} of spend covered)."
)

# ---- Trends ----------------------------------------------------------------
st.subheader("Weekly trend")
st.caption("Complete Monday-Sunday weeks only; a partial final week is excluded so it does not read as a drop.")
tr = analytics.trend(f, freq="W", by="retailer")
c1, c2 = st.columns(2)
fig = px.line(tr, x="period", y="attributed_revenue", color="retailer", markers=True,
              color_discrete_map=RETAILER_COLORS, labels={"period": "Week starting", "attributed_revenue": "Revenue ($)"},
              title="Attributed revenue by week")
fig.update_traces(line_width=2, marker_size=8)
c1.plotly_chart(fig.update_layout(**PLOT_LAYOUT), width="stretch")
fig = px.line(tr, x="period", y="roas", color="retailer", markers=True, color_discrete_map=RETAILER_COLORS,
              labels={"period": "Week starting", "roas": "ROAS (x)"}, title="ROAS by week")
fig.update_traces(line_width=2, marker_size=8)
c2.plotly_chart(fig.update_layout(**PLOT_LAYOUT), width="stretch")

# ---- Retailer comparison ---------------------------------------------------
st.subheader("Retailer comparison")
rc = analytics.retailer_comparison(f)
c1, c2 = st.columns(2)
spend_rev = rc.melt(id_vars="retailer", value_vars=["ad_spend", "attributed_revenue"], var_name="measure", value_name="usd")
spend_rev["measure"] = spend_rev["measure"].map({"ad_spend": "Ad spend", "attributed_revenue": "Revenue"})
fig = px.bar(spend_rev, x="retailer", y="usd", color="measure", barmode="group", title="Spend vs revenue",
             color_discrete_sequence=["#8a8a8a", "#6a4ce2"], labels={"usd": "USD", "retailer": ""})
c1.plotly_chart(fig.update_layout(**PLOT_LAYOUT, bargap=0.3), width="stretch")
fig = px.bar(rc, x="retailer", y="roas", color="retailer", color_discrete_map=RETAILER_COLORS, title="ROAS",
             text=rc["roas"].map(lambda v: f"{v:.2f}x"), labels={"roas": "ROAS (x)", "retailer": ""})
fig.add_hline(y=settings.roas_threshold, line_dash="dot", line_color="#8a8a8a",
              annotation_text=f"Review threshold {settings.roas_threshold:.1f}x", annotation_position="top left")
c2.plotly_chart(fig.update_layout(**PLOT_LAYOUT, showlegend=False, bargap=0.45), width="stretch")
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

# ---- Campaign watchlists ---------------------------------------------------
st.subheader("Campaigns needing attention")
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
    cm = analytics.campaign_metrics(f)
    st.dataframe(cm.drop(columns=["profit_coverage_pct"], errors="ignore"), hide_index=True, width="stretch")
    st.download_button("Download CSV", cm.to_csv(index=False), "campaign_metrics.csv", "text/csv")
