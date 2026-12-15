"""AI campaign assistant.

Flow for every question:
  1. sanitize + prompt-injection screen         (backend/security.py)
  2. connect to the MCP analytics server         (agents/mcp_client.py)
  3a. mode "llm":     LLM tool loop over the MCP tools with structured JSON output. Provider from LLM_PROVIDER:
                      Anthropic Messages API (default) or OpenAI Responses API. ("claude" = older name for "llm".)
  3b. mode "offline": deterministic intent router -> same MCP tools -> templated answer
  4. validate output (Pydantic) + grounding check (agents/grounding.py)
  5. queue recommendations as PENDING for human approval (never executed)
  6. log tokens / estimated cost / latency / tool calls  (backend/observability.py)
"""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from dataclasses import asdict, dataclass, field

from agents.grounding import check_grounding
from agents.mcp_client import MCPToolbox, mcp_toolbox
from agents.schemas import AgentAnswer, answer_json_schema
from backend import observability as obs
from backend.config import get_settings, normalize_mode
from backend.recommendations import save_pending
from backend.security import sanitize_question, screen_question
from prompts.templates import build_user_message, classify_intent, get_prompt_version

RETAILERS = {"amazon": "Amazon", "walmart": "Walmart", "target": "Target"}
CAMPAIGN_ID_RE = re.compile(r"\b(AMZ|WMT|TGT)-C\d{3}\b", re.IGNORECASE)
MAX_TOOL_RESULT_CHARS = 40_000


@dataclass
class AgentResult:
    request_id: str
    question: str
    mode: str
    intent: str
    status: str  # ok | blocked | error
    answer: dict
    tool_calls: list[dict] = field(default_factory=list)
    grounding: dict = field(default_factory=dict)
    usage: dict = field(default_factory=dict)
    latency_ms: float = 0.0
    error: str | None = None
    saved_recommendation_ids: list[int] = field(default_factory=list)
    prompt_version: str | None = None  # system prompt version used (Claude mode only)

    def to_dict(self) -> dict:
        return asdict(self)


def _empty_answer(text: str, caveats: list[str] | None = None) -> dict:
    return {"answer": text, "key_metrics": [], "recommendations": [], "caveats": caveats or []}


def extract_scope(question: str) -> dict:
    q = question.lower()
    retailers = [v for k, v in RETAILERS.items() if re.search(rf"\b{k}\b", q)]
    m = CAMPAIGN_ID_RE.search(question)
    return {"retailer": retailers[0] if len(retailers) == 1 else None,
            "campaign_id": m.group().upper() if m else None}


# --------------------------------------------------------------------------- offline agent
def _pct(v) -> str:
    return "n/a" if v is None else f"{v * 100:.1f}%"


def _spct(v) -> str:
    return "n/a" if v is None else f"{v * 100:+.1f}%"


def _x(v) -> str:
    return "n/a" if v is None else f"{v:.2f}x"


def _usd(v) -> str:
    return "n/a" if v is None else (f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}")


async def run_offline(question: str, intent: str, tb: MCPToolbox) -> dict:
    """Deterministic agent: same tools, no LLM. Used when no API key is configured, and as an eval baseline."""
    scope = extract_scope(question)
    caveats = ["Offline deterministic mode: answer assembled from tool results by templates (no LLM).",
               "Synthetic demo data."]
    km: list[dict] = []

    def metric(name, entity, value, tool):
        if value is not None:
            km.append({"name": name, "entity": entity, "value": float(value), "source_tool": tool})

    if intent == "lowest_roas":
        args = {"sort_by": "roas", "ascending": True, "limit": 5}
        if scope["retailer"]:
            args["retailer"] = scope["retailer"]
        r = await tb.call("get_campaign_metrics", args)
        if r.is_error:
            return _empty_answer(f"Tool error: {r.error}", caveats)
        lines = []
        for c in r.result["campaigns"]:
            lines.append(f"- {c['campaign_id']} ({c['retailer']}, {c['campaign_type']}): ROAS {_x(c['roas'])} "
                         f"on {_usd(c['ad_spend'])} spend")
            metric("roas", c["campaign_id"], c["roas"], "get_campaign_metrics")
            metric("ad_spend", c["campaign_id"], c["ad_spend"], "get_campaign_metrics")
        where = f" on {scope['retailer']}" if scope["retailer"] else ""
        text = f"Lowest-ROAS campaigns{where} over the full data range:\n" + "\n".join(lines)
        return {"answer": text, "key_metrics": km, "recommendations": [], "caveats": caveats}

    if intent == "best_retailer":
        r = await tb.call("compare_retailers", {})
        if r.is_error:
            return _empty_answer(f"Tool error: {r.error}", caveats)
        rows = r.result["retailers"]
        best = rows[0]
        lines = [f"- {x['retailer']}: ROAS {_x(x['roas'])}, revenue {_usd(x['attributed_revenue'])}, "
                 f"ACoS {_pct(x['acos'])}, profit {_usd(x.get('campaign_profit'))}" for x in rows]
        for x in rows:
            metric("roas", x["retailer"], x["roas"], "compare_retailers")
            metric("attributed_revenue", x["retailer"], x["attributed_revenue"], "compare_retailers")
        top_rev = max(rows, key=lambda x: x["attributed_revenue"])
        text = (f"{best['retailer']} performs best on efficiency with ROAS {_x(best['roas'])}.\n" + "\n".join(lines))
        if top_rev["retailer"] != best["retailer"]:
            text += f"\n{top_rev['retailer']} drives the most revenue ({_usd(top_rev['attributed_revenue'])}) at lower efficiency."
        caveats.append("Profit covers only products with cost data.")
        return {"answer": text, "key_metrics": km, "recommendations": [], "caveats": caveats}

    if intent == "decline_diagnosis":
        args = {"period_days": 14}
        if scope["campaign_id"]:
            args["campaign_id"] = scope["campaign_id"]
        elif scope["retailer"]:
            args.update(level="retailer", retailer=scope["retailer"])
        else:
            args["only_declines"] = True
        r = await tb.call("analyze_performance_change", args)
        if r.is_error:
            return _empty_answer(f"Tool error: {r.error}", caveats)
        res, lines = r.result, []
        for row in res["rows"][:8]:
            name = row.get("campaign_id") or row.get("retailer")
            drv = row["primary_roas_driver"] if (row["roas_change_pct"] or 0) <= -0.2 else row["primary_revenue_driver"]
            lines.append(f"- {name}: ROAS {_x(row['roas_previous'])} -> {_x(row['roas_current'])} "
                         f"({_spct(row['roas_change_pct'])}), revenue {_spct(row['revenue_change_pct'])}; "
                         f"main driver {drv.upper()} ({_spct(row.get(drv + '_change_pct'))})")
            metric("roas_change_pct", name, row["roas_change_pct"], "analyze_performance_change")
            metric("revenue_change_pct", name, row["revenue_change_pct"], "analyze_performance_change")
        cp, pp = res["current_period"], res["previous_period"]
        head = (f"Comparing {cp['start']} to {cp['end']} with {pp['start']} to {pp['end']}:" if lines
                else "No campaign's ROAS or revenue fell by 20% or more in the last 14 days.")
        text = head + ("\n" + "\n".join(lines) if lines else "")
        return {"answer": text, "key_metrics": km, "recommendations": [], "caveats": caveats}

    if intent == "budget_review":
        r = await tb.call("get_budget_review_candidates", {})
        if r.is_error:
            return _empty_answer(f"Tool error: {r.error}", caveats)
        recs = []
        for c in r.result["candidates"]:
            recs.append({"campaign_id": c["campaign_id"], "action_type": c["action_type"], "rationale": c["rationale"],
                         "supporting_metrics": [{"name": k, "value": float(v)} for k, v in c["supporting_metrics"].items()
                                                if v is not None]})
        counts: dict[str, int] = {}
        for c in recs:
            counts[c["action_type"]] = counts.get(c["action_type"], 0) + 1
        text = (f"{len(recs)} campaigns are flagged for budget review (pending human approval; nothing has been "
                "changed):\n" + "\n".join(f"- {k.replace('_', ' ')}: {v}" for k, v in counts.items()))
        return {"answer": text, "key_metrics": km, "recommendations": recs, "caveats": caveats}

    if intent == "weekly_report":
        r = await tb.call("generate_weekly_report", {})
        if r.is_error:
            return _empty_answer(f"Tool error: {r.error}", caveats)
        s = r.result
        c, w = s["kpis_current"], s["week_over_week_change"]
        for k in ["ad_spend", "attributed_revenue", "roas"]:
            metric(k, "all", c[k], "generate_weekly_report")
            metric(f"{k}_wow_change", "all", w[k], "generate_weekly_report")
        text = (f"Weekly report for {s['week_start']} to {s['week_end']} is ready ({s['files']['excel']}).\n"
                f"- Spend {_usd(c['ad_spend'])} ({_spct(w['ad_spend'])} WoW), revenue {_usd(c['attributed_revenue'])} "
                f"({_spct(w['attributed_revenue'])} WoW), ROAS {_x(c['roas'])} ({_spct(w['roas'])} WoW).\n"
                f"- Best retailer: {s['best_retailer_by_roas']['retailer']} ({_x(s['best_retailer_by_roas']['roas'])}).\n"
                f"- {len(s['underperforming_campaigns'])} campaigns below ROAS target; "
                f"{len(s['declining_campaigns'])} declined week over week.")
        return {"answer": text, "key_metrics": km, "recommendations": [], "caveats": caveats}

    # general fallback: overall KPIs
    args = {"limit": 3}
    if scope["retailer"]:
        args["retailer"] = scope["retailer"]
    if scope["campaign_id"]:
        args["campaign_id"] = scope["campaign_id"]
    r = await tb.call("get_campaign_metrics", args)
    if r.is_error:
        return _empty_answer(f"Tool error: {r.error}", caveats)
    t = r.result["totals_for_filter"]
    for k in ["ad_spend", "attributed_revenue", "roas"]:
        metric(k, scope["campaign_id"] or scope["retailer"] or "all", t.get(k), "get_campaign_metrics")
    text = (f"Overall{' for ' + (scope['campaign_id'] or scope['retailer']) if (scope['campaign_id'] or scope['retailer']) else ''} "
            f"({t.get('start_date')} to {t.get('end_date')}): spend {_usd(t.get('ad_spend'))}, revenue "
            f"{_usd(t.get('attributed_revenue'))}, ROAS {_x(t.get('roas'))}, CTR {_pct(t.get('ctr'))}, "
            f"conversion rate {_pct(t.get('cvr'))}.\nIn offline mode I can answer: lowest-ROAS campaigns, best retailer, "
            "why performance declined, which campaigns to review for budget changes, and the weekly report.")
    return {"answer": text, "key_metrics": km, "recommendations": [], "caveats": caveats}


# --------------------------------------------------------------------------- Claude agent
async def run_claude(question: str, intent: str, tb: MCPToolbox, usage: dict, prompt_version: str | None = None) -> dict:
    import anthropic  # imported lazily so offline mode works without the SDK configured

    s = get_settings()
    pv = get_prompt_version(prompt_version or s.prompt_version)
    client = anthropic.AsyncAnthropic()
    scope = extract_scope(question)
    scope_txt = f" for {scope['campaign_id'] or scope['retailer']}" if (scope["campaign_id"] or scope["retailer"]) else ""
    messages: list[dict] = [{"role": "user", "content": build_user_message(question, intent, scope_txt, pv.use_task_templates)}]
    tools = tb.anthropic_tool_specs()
    system = [{"type": "text", "text": pv.system, "cache_control": {"type": "ephemeral"}}]

    for _ in range(s.llm_max_tool_rounds):
        resp = await client.beta.messages.create(
            model=s.llm_model,
            max_tokens=16000,
            system=system,
            tools=tools,
            messages=messages,
            output_config={"effort": s.llm_effort, "format": {"type": "json_schema", "schema": answer_json_schema()}},
            # Server-side fallback if a safety classifier declines the request on the primary model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        usage["input_tokens"] += resp.usage.input_tokens or 0
        usage["output_tokens"] += resp.usage.output_tokens or 0
        usage["api_calls"] += 1
        if resp.stop_reason == "refusal":
            return _empty_answer("The model declined to answer this request.", ["Model refusal."])
        if resp.stop_reason == "tool_use":
            messages.append({"role": "assistant", "content": resp.content})
            results = []
            for block in resp.content:
                if block.type != "tool_use":
                    continue
                rec = await tb.call(block.name, dict(block.input or {}))
                content = rec.error if rec.is_error else json.dumps(rec.result, default=str)[:MAX_TOOL_RESULT_CHARS]
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": content,
                                "is_error": rec.is_error})
            messages.append({"role": "user", "content": results})  # all results in ONE user message
            continue
        if resp.stop_reason == "max_tokens":
            raise RuntimeError("Model output hit max_tokens before finishing.")
        text = "".join(b.text for b in resp.content if b.type == "text")
        return AgentAnswer.model_validate(json.loads(text)).model_dump()
    raise RuntimeError(f"No final answer after {s.llm_max_tool_rounds} tool rounds.")


# --------------------------------------------------------------------------- OpenAI agent
async def run_openai(question: str, intent: str, tb: MCPToolbox, usage: dict, prompt_version: str | None = None) -> dict:
    """Same contract as run_claude: same prompt version, MCP tools, JSON schema and Pydantic validation.

    Uses the Responses API: on current OpenAI reasoning models, Chat Completions does not allow function
    tools together with reasoning. Each turn continues from the previous response (previous_response_id),
    so the model's reasoning items stay with the conversation on OpenAI's side.
    """
    import openai  # imported lazily so other modes work without it configured

    s = get_settings()
    if not s.openai_model:
        raise RuntimeError("Set OPENAI_MODEL to use LLM_PROVIDER=openai.")
    pv = get_prompt_version(prompt_version or s.prompt_version)
    client = openai.AsyncOpenAI()
    scope = extract_scope(question)
    scope_txt = f" for {scope['campaign_id'] or scope['retailer']}" if (scope["campaign_id"] or scope["retailer"]) else ""
    tools = tb.openai_tool_specs()
    text_format = {"format": {"type": "json_schema", "name": "agent_answer", "schema": answer_json_schema(), "strict": True}}
    next_input: list[dict] = [{"role": "user", "content": build_user_message(question, intent, scope_txt, pv.use_task_templates)}]
    previous_id = None

    for _ in range(s.llm_max_tool_rounds):
        resp = await client.responses.create(model=s.openai_model, instructions=pv.system, input=next_input, tools=tools,
                                             text=text_format, max_output_tokens=16000, previous_response_id=previous_id)
        usage["input_tokens"] += resp.usage.input_tokens or 0
        usage["output_tokens"] += resp.usage.output_tokens or 0
        usage["api_calls"] += 1
        previous_id = resp.id
        calls = [item for item in resp.output if item.type == "function_call"]
        if calls:
            next_input = []
            for call in calls:
                try:
                    args = json.loads(call.arguments or "{}")
                except json.JSONDecodeError:
                    args = None
                if not isinstance(args, dict):
                    content = "Tool arguments were not a valid JSON object. Call the tool again with valid JSON."
                else:
                    rec = await tb.call(call.name, args)
                    content = rec.error if rec.is_error else json.dumps(rec.result, default=str)[:MAX_TOOL_RESULT_CHARS]
                next_input.append({"type": "function_call_output", "call_id": call.call_id, "output": content})
            continue
        parts = [c for item in resp.output if item.type == "message" for c in item.content]
        if any(c.type == "refusal" for c in parts):
            return _empty_answer("The model declined to answer this request.", ["Model refusal."])
        if resp.status == "incomplete":
            raise RuntimeError(f"Model response incomplete: {getattr(resp.incomplete_details, 'reason', 'unknown')}.")
        text = "".join(c.text for c in parts if c.type == "output_text")
        return AgentAnswer.model_validate(json.loads(text)).model_dump()
    raise RuntimeError(f"No final answer after {s.llm_max_tool_rounds} tool rounds.")


async def run_llm(question: str, intent: str, tb: MCPToolbox, usage: dict, prompt_version: str | None = None) -> dict:
    runner = run_openai if get_settings().llm_provider == "openai" else run_claude
    return await runner(question, intent, tb, usage, prompt_version)


# --------------------------------------------------------------------------- entry point
def _root_cause(exc: BaseException) -> BaseException:
    """anyio task groups (used by the MCP client) wrap errors in ExceptionGroup; log the real one."""
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return exc



async def ask(question: str, mode: str | None = None, save_recommendations: bool = True,
              prompt_version: str | None = None) -> AgentResult:
    s = get_settings()
    prompt_version = prompt_version or s.prompt_version
    request_id = uuid.uuid4().hex[:16]
    mode = normalize_mode(mode) or s.resolved_agent_mode()
    start = time.perf_counter()
    usage = {"input_tokens": 0, "output_tokens": 0, "api_calls": 0}

    try:
        question = sanitize_question(question, s.max_question_chars)
    except ValueError as exc:
        return AgentResult(request_id, str(question)[:200], mode, "invalid", "blocked", _empty_answer(str(exc)), error=str(exc))
    allowed, reason = screen_question(question)
    intent = classify_intent(question)
    if not allowed:
        obs.log_event("question_blocked", request_id=request_id, reason="prompt_injection_screen")
        return AgentResult(request_id, question, mode, intent, "blocked", _empty_answer(reason), error="blocked_by_screen")

    status, error, answer, tb_calls = "ok", None, None, []
    try:
        async with mcp_toolbox() as tb:
            if mode == "llm":
                answer = await run_llm(question, intent, tb, usage, prompt_version)
            else:
                answer = await run_offline(question, intent, tb)
            tb_calls = tb.calls
    except Exception as exc:  # API errors, MCP transport errors, schema validation errors
        root = _root_cause(exc)
        status, error = "error", f"{type(root).__name__}: {root}"
        answer = _empty_answer("Sorry, the assistant could not complete this request. The error has been logged.")

    latency = (time.perf_counter() - start) * 1000
    tool_results = [(c.name, c.result) for c in tb_calls if c.result is not None]
    grounding = check_grounding(answer, tool_results).as_dict() if status == "ok" else {}
    if grounding.get("unsupported_campaign_ids"):
        bad = set(grounding["unsupported_campaign_ids"])
        answer["recommendations"] = [r for r in answer["recommendations"] if r["campaign_id"] not in bad]
        answer["caveats"].append("Some recommendations were removed because they referenced unknown campaigns.")

    saved = []
    if status == "ok" and save_recommendations and answer["recommendations"]:
        saved = save_pending([{**r, "supporting_metrics": {m["name"]: m["value"] for m in r["supporting_metrics"]}}
                              for r in answer["recommendations"]], question, mode)

    model = s.active_model if mode == "llm" else None
    obs.record_llm_call(request_id, mode, model, usage["input_tokens"] if mode == "llm" else None,
                        usage["output_tokens"] if mode == "llm" else None, latency, status, error)
    obs.record_tool_calls(request_id, tb_calls)
    usage["estimated_cost_usd"] = obs.estimate_cost_usd(model or "", usage["input_tokens"], usage["output_tokens"])
    return AgentResult(
        request_id=request_id, question=question, mode=mode, intent=intent, status=status, answer=answer,
        tool_calls=[{"name": c.name, "arguments": c.arguments, "latency_ms": round(c.latency_ms, 1),
                     "is_error": c.is_error, "error": c.error} for c in tb_calls],
        grounding=grounding, usage=usage, latency_ms=round(latency, 1), error=error, saved_recommendation_ids=saved,
        prompt_version=prompt_version if mode == "llm" else None,
    )


def ask_sync(question: str, mode: str | None = None, save_recommendations: bool = True,
             prompt_version: str | None = None) -> AgentResult:
    return asyncio.run(ask(question, mode, save_recommendations, prompt_version))


if __name__ == "__main__":
    import sys

    res = ask_sync(" ".join(sys.argv[1:]) or "Which retailer is performing best?", save_recommendations=False)
    print(json.dumps(res.to_dict(), indent=2, default=str))
