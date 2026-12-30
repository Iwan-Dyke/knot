"""Character limits for actual MCP tool results. Do not truncate a receipt."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent
from pydantic import Field

from knot.retrieval_engine.response import serialise

Budget = Annotated[int | None, Field(ge=2048, le=131072, strict=True)]


def checked_budget(max_chars: int | None, ceiling: int) -> int:
    budget = ceiling if max_chars is None else max_chars
    if budget > ceiling:
        raise ToolError('Requested budget exceeds the server ceiling.')
    return budget


def result_size(result: CallToolResult) -> int:
    """Canonical tool-result characters, excluding SDK protocol metadata."""
    body = result.model_dump(mode='json', by_alias=True, exclude_none=True, exclude={'meta'})
    return len(serialise(body))


def text_size(text: str) -> int:
    return result_size(CallToolResult(content=[TextContent(type='text', text=text)]))


def encode(payload: dict[str, Any]) -> tuple[str, int]:
    text = serialise(payload)
    return text, text_size(text)
