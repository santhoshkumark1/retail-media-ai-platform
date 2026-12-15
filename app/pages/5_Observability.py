from __future__ import annotations

import plotly.express as px
import streamlit as st
from ui import PLOT_LAYOUT, page_header  # noqa: I001

from backend import observability as obs

page_header("LLM & Tool Observability", "Token usage, estimated cost, latency, errors and execution logs",
            eyebrow="LLMOps")
st.caption("**Measured:** token counts (from the API `usage` field), latency, status, errors.  "
           "**Estimated:** cost, computed from public list prices; excludes caching discounts and negotiated rates.")

calls = obs.llm_call_log()
tools = obs.tool_call_log()
if calls.empty:
    st.info("No assistant requests logged yet.")
    st.stop()

llm = calls[calls["mode"].isin(["llm", "claude"])]  # "claude" = older name of the LLM mode
c = st.columns(6)
c[0].metric("Requests", len(calls))
c[1].metric("Error rate", f"{(calls['status'] == 'error').mean() * 100:.1f}%")
def dur(ms: float) -> str:
    return f"{ms / 1000:.2f} s" if ms >= 1000 else f"{ms:.0f} ms"


c[2].metric("p50 latency", dur(calls["latency_ms"].median()))
c[3].metric("p95 latency", dur(calls["latency_ms"].quantile(0.95)))
c[4].metric("Tokens (measured)", f"{int(llm['input_tokens'].fillna(0).sum() + llm['output_tokens'].fillna(0).sum()):,}")
c[5].metric("Est. cost (USD)", f"${llm['estimated_cost_usd'].fillna(0).sum():.3f}")
if llm.empty:
    st.caption("All requests so far ran in offline mode, so there are no token or cost figures.")

left, right = st.columns(2)
fig = px.histogram(calls, x="latency_ms", color="mode", nbins=30, title="End-to-end latency (ms)",
                   color_discrete_map={"offline": "#c9a96e", "llm": "#9fb4d9", "claude": "#9fb4d9"})
left.plotly_chart(fig.update_layout(**PLOT_LAYOUT), width="stretch")
if not tools.empty:
    agg = tools.groupby("tool_name").agg(calls=("id", "count"), p50_ms=("latency_ms", "median"),
                                         errors=("status", lambda s: (s == "error").sum())).reset_index()
    fig = px.bar(agg.sort_values("calls"), x="calls", y="tool_name", orientation="h", title="MCP tool calls",
                 color_discrete_sequence=["#9fb4d9"], hover_data=["p50_ms", "errors"])
    right.plotly_chart(fig.update_layout(**PLOT_LAYOUT), width="stretch")

st.subheader("Request log")
st.dataframe(calls, hide_index=True, width="stretch")
st.subheader("Tool call log")
st.dataframe(tools, hide_index=True, width="stretch")
