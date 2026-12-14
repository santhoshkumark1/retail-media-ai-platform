from __future__ import annotations

import json

import streamlit as st
from ui import fmt_num, page_header  # noqa: I001

from backend import recommendations as recs

page_header("Recommendation Approvals", "Human-in-the-loop review of AI and rule-based budget recommendations",
            eyebrow="Human in the loop")
st.warning("Approving a recommendation only records the decision. This system has no ability to change "
           "budgets in any retailer account; approved items are exported for a person to action manually.", icon="🔒")

reviewer = st.text_input("Reviewer name", value=st.session_state.get("reviewer", ""), max_chars=100)
st.session_state["reviewer"] = reviewer

pending = recs.list_recommendations("pending")
st.subheader(f"Pending ({len(pending)})")
if pending.empty:
    st.info("No pending recommendations. Ask the assistant which campaigns to review for budget adjustments.")
for r in pending.head(50).itertuples():
    with st.container(border=True):
        c1, c2 = st.columns([4, 1])
        c1.markdown(f"**{r.campaign_id}** · `{r.action_type}`  \n{r.proposed_change}  \n_{r.rationale}_")
        metrics = json.loads(r.supporting_metrics_json or "{}")
        c1.caption(" · ".join(f"{k}: {fmt_num(v)}" for k, v in metrics.items()))
        c1.caption(f"Source: {r.agent_mode} agent · question: “{(r.source_question or '')[:120]}”")
        note = c2.text_input("Note", key=f"note_{r.id}", label_visibility="collapsed", placeholder="Note (optional)")
        if c2.button("Approve", key=f"a_{r.id}", type="primary", disabled=not reviewer.strip()):
            recs.decide(r.id, "approved", reviewer, note)
            st.rerun()
        if c2.button("Reject", key=f"r_{r.id}", disabled=not reviewer.strip()):
            recs.decide(r.id, "rejected", reviewer, note)
            st.rerun()
if not reviewer.strip() and not pending.empty:
    st.caption("Enter a reviewer name to enable Approve / Reject.")

st.subheader("Decision history")
done = recs.list_recommendations()
done = done[done["status"] != "pending"] if not done.empty else done
if done.empty:
    st.caption("No decisions yet.")
else:
    st.dataframe(done[["id", "campaign_id", "action_type", "status", "reviewer", "reviewed_at", "review_note"]],
                 hide_index=True, width="stretch")
    approved = done[done["status"] == "approved"]
    st.download_button("Export approved action list (CSV)", approved.to_csv(index=False),
                       "approved_actions_for_manual_execution.csv", "text/csv", disabled=approved.empty)
