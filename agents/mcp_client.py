"""MCP client: launches the analytics MCP server over stdio and calls its tools.

The agent never imports analytics code directly; it only sees what the MCP server
exposes. That keeps the tool contract identical for our app, Claude Code and Claude Desktop.
"""
from __future__ import annotations

import json
import os
import sys
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from backend.config import PROJECT_ROOT

SERVER_PARAMS = StdioServerParameters(
    command=sys.executable,
    args=["-m", "mcp_server.server"],
    cwd=str(PROJECT_ROOT),
    # pass through only what the server needs (DB URLs, thresholds) - never the LLM API key
    env={k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "OPENAI_"))},
)


def _attr(obj, *names):
    """MCP SDK 2.x uses snake_case fields; 1.x used camelCase. Support both."""
    for n in names:
        if hasattr(obj, n):
            return getattr(obj, n)
    return None


@dataclass
class ToolCallRecord:
    name: str
    arguments: dict
    result: dict | None
    is_error: bool
    latency_ms: float
    error: str | None = None


@dataclass
class MCPToolbox:
    session: ClientSession
    tools: list = field(default_factory=list)
    calls: list[ToolCallRecord] = field(default_factory=list)

    def anthropic_tool_specs(self) -> list[dict]:
        """MCP tool definitions -> Claude Messages API tool format."""
        return [{"name": t.name, "description": t.description or "", "input_schema": _attr(t, "input_schema", "inputSchema")}
                for t in self.tools]

    def openai_tool_specs(self) -> list[dict]:
        """MCP tool definitions -> OpenAI Responses API function-tool format.

        strict=False because MCP schemas have optional parameters, which OpenAI's strict mode does not allow.
        Arguments are still validated by the MCP server (Pydantic) before any tool runs.
        """
        return [{"type": "function", "name": t.name, "description": t.description or "",
                 "parameters": _attr(t, "input_schema", "inputSchema"), "strict": False}
                for t in self.tools]

    async def call(self, name: str, arguments: dict | None = None) -> ToolCallRecord:
        arguments = arguments or {}
        start = time.perf_counter()
        try:
            res = await self.session.call_tool(name, arguments)
            text = "".join(getattr(c, "text", "") for c in (res.content or []))
            is_error = bool(_attr(res, "is_error", "isError"))
            payload = _attr(res, "structured_content", "structuredContent")
            if payload is None:
                payload = json.loads(text) if text.strip().startswith(("{", "[")) else {"text": text}
            if isinstance(payload, dict) and set(payload) == {"result"}:
                payload = payload["result"]
            rec = ToolCallRecord(name, arguments, None if is_error else payload, is_error,
                                 (time.perf_counter() - start) * 1000, error=text if is_error else None)
        except Exception as exc:  # transport or validation failure
            rec = ToolCallRecord(name, arguments, None, True, (time.perf_counter() - start) * 1000, error=str(exc))
        self.calls.append(rec)
        return rec


@asynccontextmanager
async def mcp_toolbox():
    async with stdio_client(SERVER_PARAMS) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            yield MCPToolbox(session=session, tools=list(listed.tools))
