"""MCP server exposing the knowledge index tools (Model Context Protocol, official Python SDK / FastMCP).

Run over stdio for an MCP client:  python -m app.mcp_server
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from app.config import get_settings
from app.llm import build_composer
from app.store import Store, build_store
from app.tools import freshness, search_rules, utcnow

mcp = FastMCP("realtime-knowledge-events")
_ctx: dict[str, Any] = {}


def bind(store: Store) -> None:
    _ctx["store"] = store


def _s() -> Store:
    if "store" not in _ctx:
        bind(build_store(get_settings().database_url))
    return _ctx["store"]


@mcp.tool(name="rules.search")
def rules_search(query: str) -> list[dict[str, Any]]:
    """Active rules matching the query, with source event ids and source times."""
    return search_rules(_s(), query)


@mcp.tool(name="index.freshness")
def index_freshness() -> dict[str, Any]:
    """Index age in minutes and whether it is stale (older than the warning threshold)."""
    return freshness(_s(), utcnow(), get_settings().warn_minutes)


if __name__ == "__main__":
    mcp.run()
