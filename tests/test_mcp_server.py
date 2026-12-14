"""Integration tests: real MCP server subprocess over stdio, real MCP client."""
import asyncio

from agents.mcp_client import mcp_toolbox

EXPECTED_TOOLS = {"get_data_coverage", "get_campaign_metrics", "compare_retailers", "find_underperforming_campaigns",
                  "analyze_performance_change", "get_budget_review_candidates", "generate_weekly_report"}


def _run(coro):
    return asyncio.run(coro)


def test_tools_listed_and_schemas_exposed():
    async def go():
        async with mcp_toolbox() as tb:
            specs = tb.anthropic_tool_specs()
            assert {s["name"] for s in specs} == EXPECTED_TOOLS
            assert all(s["description"] and s["input_schema"]["type"] == "object" for s in specs)
            assert not any("sql" in s["name"] or "execute" in s["name"] for s in specs)
    _run(go())


def test_tool_calls_return_structured_metrics():
    async def go():
        async with mcp_toolbox() as tb:
            r = await tb.call("compare_retailers", {})
            assert not r.is_error and r.result["retailers"][0]["retailer"] == "Target"
            r = await tb.call("find_underperforming_campaigns", {"roas_threshold": 1.0})
            assert all(c["roas"] < 1.0 for c in r.result["campaigns"])
            r = await tb.call("analyze_performance_change", {"campaign_id": "wmt-c002"})
            assert r.result["rows"][0]["campaign_id"] == "WMT-C002"
            r = await tb.call("get_budget_review_candidates", {})
            assert r.result["requires_human_approval"] is True and r.result["count"] > 0
            r = await tb.call("generate_weekly_report", {})
            assert r.result["files"]["excel"].endswith(".xlsx")
    _run(go())


def test_invalid_arguments_return_tool_errors():
    async def go():
        async with mcp_toolbox() as tb:
            bad = [("get_campaign_metrics", {"retailer": "Costco"}),
                   ("get_campaign_metrics", {"campaign_id": "x'; DROP TABLE campaigns;--"}),
                   ("get_campaign_metrics", {"start_date": "yesterday"}),
                   ("compare_retailers", {"start_date": "2026-11-30", "end_date": "2026-11-01"}),
                   ("find_underperforming_campaigns", {"roas_threshold": -1})]
            for name, args in bad:
                r = await tb.call(name, args)
                assert r.is_error, (name, args)
            r = await tb.call("get_campaign_metrics", {"start_date": "yesterday"})
            assert "YYYY-MM-DD" in r.error  # actionable message reaches the model
    _run(go())
