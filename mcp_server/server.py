"""pagila-support-mcp — exposes the database-backed tools via MCP stdio.

Run:  python -m mcp_server.server

The server reuses the in-process tool registry, so the same Pydantic schemas
and validation logic apply whether a tool is invoked from an in-process agent
or an external MCP client.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, TextContent, Tool as MCPTool

from app.schemas import ToolError
from app.tools import TOOLS

EXPOSED = (
    "search_film_catalog",
    "get_customer_streaming_subscription",
    "get_customer_rental_history",
    "search_kb",
)


def _to_mcp_tool(name: str) -> MCPTool:
    tool = TOOLS[name]
    return MCPTool(
        name=tool.name,
        description=tool.description,
        inputSchema=tool.input_schema(),
    )


def build_server() -> Server:
    server = Server("pagila-support-mcp")

    @server.list_tools()
    async def list_tools() -> list[MCPTool]:
        return [_to_mcp_tool(n) for n in EXPOSED]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict[str, Any]) -> CallToolResult:
        if name not in EXPOSED:
            return CallToolResult(
                content=[
                    TextContent(
                        type="text",
                        text=json.dumps(
                            {"error": "tool_not_exposed", "detail": f"unknown tool: {name}"}
                        ),
                    )
                ],
                isError=True,
            )

        conv_id = f"mcp-{uuid.uuid4().hex[:8]}"
        result = TOOLS[name].invoke(arguments or {}, conversation_id=conv_id)
        payload = json.dumps(result.model_dump(mode="json"))
        # Tool.invoke() returns a ToolError envelope on failure rather than
        # raising. Surface that as an MCP error so clients can distinguish
        # success from failure on the wire.
        is_error = isinstance(result, ToolError)
        return CallToolResult(
            content=[TextContent(type="text", text=payload)],
            isError=is_error,
        )

    return server


async def run() -> None:
    server = build_server()
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(run())
