"""Tool registry with MCP-ready metadata.

Every tool declares the same envelope (name, description, input_schema, output_schema,
auth, ownership, error_codes) so the same definitions can be served from a local
MCP server or imported directly by in-process agents. The MCP server in
``mcp_server/server.py`` reads from this registry directly.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

from app.schemas import ToolCallLog, ToolError

log = logging.getLogger("tools")


@dataclass
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    handler: Callable[[BaseModel], BaseModel]
    auth: str = "internal_service_account"
    ownership: str = "support-platform-team"
    error_codes: tuple[str, ...] = ("invalid_input", "not_found", "internal_error")
    side_effects: bool = False
    pii_class: str = "none"  # none | low | medium | high
    tags: tuple[str, ...] = field(default_factory=tuple)

    def input_schema(self) -> dict[str, Any]:
        return self.input_model.model_json_schema()

    def output_schema(self) -> dict[str, Any]:
        return self.output_model.model_json_schema()

    def mcp_metadata(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema(),
            "output_schema": self.output_schema(),
            "auth": self.auth,
            "ownership": self.ownership,
            "error_codes": list(self.error_codes),
            "side_effects": self.side_effects,
            "pii_class": self.pii_class,
            "tags": list(self.tags),
        }

    def invoke(self, raw_args: dict[str, Any], conversation_id: str) -> BaseModel:
        started = time.perf_counter()
        status = "ok"
        error: str | None = None
        try:
            args = self.input_model.model_validate(raw_args)
        except ValidationError as e:
            status = "error"
            error = "invalid_input"
            log.warning(
                "tool_call",
                extra={
                    **ToolCallLog(
                        conversation_id=conversation_id,
                        tool_name=self.name,
                        status=status,
                        latency_ms=int((time.perf_counter() - started) * 1000),
                        error=error,
                        tool_args=raw_args,
                    ).model_dump(),
                    "validation_errors": e.errors(),
                },
            )
            return ToolError(error="invalid_input", detail=str(e))

        try:
            result = self.handler(args)
        except Exception as exc:
            status = "error"
            error = type(exc).__name__
            log.exception(
                "tool_call",
                extra=ToolCallLog(
                    conversation_id=conversation_id,
                    tool_name=self.name,
                    status=status,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    error=error,
                    tool_args=raw_args,
                ).model_dump(),
            )
            return ToolError(error="internal_error", detail=str(exc))

        log.info(
            "tool_call",
            extra=ToolCallLog(
                conversation_id=conversation_id,
                tool_name=self.name,
                status=status,
                latency_ms=int((time.perf_counter() - started) * 1000),
                tool_args=raw_args,
            ).model_dump(),
        )
        return result


_REGISTRY: dict[str, Tool] = {}


def register(tool: Tool) -> Tool:
    if tool.name in _REGISTRY:
        raise ValueError(f"duplicate tool: {tool.name}")
    _REGISTRY[tool.name] = tool
    return tool


def get_tool(name: str) -> Tool:
    return _REGISTRY[name]


# The TOOLS view is populated lazily by importing the tool modules.
def _load() -> dict[str, Tool]:
    from app.tools import film_catalog, handoff, kb, rental_history, subscription  # noqa: F401
    return _REGISTRY


TOOLS: dict[str, Tool] = _load()
