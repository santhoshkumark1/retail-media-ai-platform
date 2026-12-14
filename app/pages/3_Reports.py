from __future__ import annotations

import os

import pandas as pd
import streamlit as st
from sqlalchemy import select
from ui import page_header  # noqa: I001

from backend.config import get_settings
from database import db
from workflows.reporting import run_and_log

page_header("Automated Reports", "Weekly Excel report + executive summary", eyebrow="Workflow automation")
settings = get_settings()

c1, c2 = st.columns([1, 2])
with c1:
    st.markdown("**Schedule**")
    st.code(f"cron: {os.getenv('REPORT_CRON', '0 8 * * MON')} ({os.getenv('REPORT_TZ', 'UTC')})")
    st.caption("Runs in the `scheduler` service (`python -m workflows.scheduler`).")
    if st.button("Run weekly report now", type="primary"):
        with st.spinner("Building report…"):
            try:
                st.session_state["report"] = run_and_log("manual")
            except RuntimeError as exc:
                st.error(str(exc))
with c2:
    rep = st.session_state.get("report")
    if rep:
        st.markdown(rep["executive_summary_md"])

st.subheader("Generated files")
files = sorted(settings.reports_dir.glob("weekly_report_*"), reverse=True) if settings.reports_dir.exists() else []
if not files:
    st.caption("No reports yet.")
for f in files[:12]:
    mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if f.suffix == ".xlsx" else "text/markdown"
    st.download_button(f"⬇ {f.name}", f.read_bytes(), f.name, mime, key=f.name)

st.subheader("Run history")
with db.get_engine().connect() as conn:
    runs = pd.DataFrame(conn.execute(select(db.report_runs).order_by(db.report_runs.c.id.desc()).limit(50)).mappings().all())
if runs.empty:
    st.caption("No runs recorded.")
else:
    st.dataframe(runs, hide_index=True, width="stretch")
