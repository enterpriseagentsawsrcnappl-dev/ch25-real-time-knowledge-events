import asyncio

import pytest

from app import mcp_server
from app.seed import seed
from app.store import MemoryStore


@pytest.fixture(autouse=True)
def bound():
    store = MemoryStore()
    seed(store)
    mcp_server.bind(store)


def test_mcp_server_exposes_the_two_index_tools():
    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert names == {"rules.search", "index.freshness"}


def test_mcp_rules_search_returns_source_event():
    result = asyncio.run(mcp_server.mcp.call_tool("rules.search", {"query": "margin call settlement"}))
    assert "EVT-0002" in str(result)


def test_mcp_freshness_reports_the_index_state():
    result = asyncio.run(mcp_server.mcp.call_tool("index.freshness", {}))
    assert "stale" in str(result)
