from __future__ import annotations

import pandas as pd
import streamlit as st
from ui import fmt_num, page_header  # noqa: I001

from agents.campaign_agent import ask_sync
from backend.config import get_settings
from prompts.templates import list_prompt_versions

page_header("AI Campaign Assistant", "Ask questions in plain English. Answers come from MCP analytics tools.",
            eyebrow="AI copilot · MCP tools")
settings = get_settings()
mode = settings.resolved_agent_mode()
versions = list_prompt_versions()
prompt_version = None
if mode == "llm":
    left, right = st.columns([3, 2])
    left.success("Mode: **LLM agent** with MCP tool calling. Every number is checked against tool results.", icon="🤖")
    prompt_version = right.selectbox(
        "Prompt version", sorted(versions), index=sorted(versions).index(settings.prompt_version)
        if settings.prompt_version in versions else 0,
        format_func=lambda v: f"{v} · {versions[v].name}", help="System prompts live in prompts/versions/.")
else:
    st.warning("Mode: **Offline deterministic agent** (no LLM API key configured). Questions are routed to "
               "the same MCP tools and answered with templates. Add a key to `.env` to enable the LLM agent.", icon="🧭")

EXAMPLES = [
    "Which campaigns have the lowest ROAS?",
    "Which retailer is performing best?",
    "Why has campaign performance declined?",
    "Which campaigns should be reviewed for potential budget adjustments?",
    "Generate a weekly campaign performance report.",
]
st.write("**Try an example:**")
cols = st.columns(len(EXAMPLES))
for c, q in zip(cols, EXAMPLES):
    if c.button(q, width="stretch"):
        st.session_state["question"] = q

# Deep link: /AI_Assistant?q=... pre-fills and runs a question once.
if "q" in st.query_params and not st.session_state.get("deep_link_done"):
    st.session_state["question"] = st.query_params["q"][: settings.max_question_chars]
    st.session_state["last_result"] = ask_sync(st.session_state["question"]).to_dict()
    st.session_state["deep_link_done"] = True

question = st.text_area("Your question", key="question", max_chars=settings.max_question_chars, height=80)
if st.button("Ask", type="primary") and question.strip():
    with st.spinner("Calling MCP tools…"):
        st.session_state["last_result"] = ask_sync(question, prompt_version=prompt_version).to_dict()

res = st.session_state.get("last_result")
if res:
    if res["status"] == "blocked":
        st.error(res["answer"]["answer"], icon="🛡️")
        st.stop()
    if res["status"] == "error":
        st.error(f"{res['answer']['answer']}\n\n`{res['error']}`")
        st.stop()
    st.markdown("### Answer")
    st.markdown(res["answer"]["answer"].replace("\n", "  \n"))
    g = res["grounding"]
    if g.get("grounded") and g["numbers_checked"] + g["key_metrics_checked"] == 0:
        st.success("Grounded: the answer makes no numeric claims, and every recommended campaign was returned by a "
                   "tool.", icon="✅")
    elif g.get("grounded"):
        st.success(f"Grounded: all {g['numbers_checked']} numbers in the answer and {g['key_metrics_checked']} key "
                   "metrics trace back to tool results.", icon="✅")
    else:
        st.error(f"Grounding check failed: {g.get('unsupported_claims')} unsupported claim(s): "
                 f"{g.get('unsupported_numbers')} {g.get('unsupported_key_metrics')}", icon="⚠️")
    for cav in res["answer"]["caveats"]:
        st.caption(f"• {cav}")

    recs = res["answer"]["recommendations"]
    if recs:
        n_new = len(res["saved_recommendation_ids"])
        st.markdown(f"### Recommendations ({len(recs)}): {n_new} newly queued for approval")
        if n_new < len(recs):
            st.caption(f"{len(recs) - n_new} were already waiting in the queue and were not duplicated.")
        st.caption("Nothing has been changed. A human must approve or reject each item on the Recommendations page.")
        st.dataframe(pd.DataFrame([{**r, "supporting_metrics": ", ".join(f"{m['name']}={fmt_num(m['value'])}"
                                                                          for m in r["supporting_metrics"])} for r in recs]),
                     hide_index=True, width="stretch")

    with st.expander("Key metrics (structured output)"):
        st.dataframe(pd.DataFrame(res["answer"]["key_metrics"]), hide_index=True, width="stretch")
    with st.expander(f"Tool calls ({len(res['tool_calls'])}) · latency {res['latency_ms']:.0f} ms"):
        st.dataframe(pd.DataFrame(res["tool_calls"]), hide_index=True, width="stretch")
        u = res["usage"]
        if res["mode"] in {"llm", "claude"}:
            st.write(f"Prompt {res.get('prompt_version') or 'n/a'} · "
                     f"Tokens (measured): {u['input_tokens']:,} in / {u['output_tokens']:,} out · "
                     f"estimated cost ${u.get('estimated_cost_usd') or 0:.4f}")
    with st.expander("Raw JSON"):
        st.json(res)
