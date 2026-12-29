# MCP agent invocations

This sequence diagram shows how an MCP client calls the two read-only tools in `app/mcp_server.py`. Both tools call functions in `app/tools.py` directly and return results without an agent. The server does not expose publishing, the update run or the archive, and its tools do not check the `X-User-Id` header.

```mermaid
sequenceDiagram
    participant C as MCP client
    participant M as MCP server (app/mcp_server.py)
    participant T as Tools (app/tools.py)
    participant ST as Store (app/store.py)
    C->>M: tool rules.search(query)
    M->>M: _s binds the store on first use
    M->>T: search_rules(store, query)
    T->>ST: list rule records
    M-->>C: active rules with source event id and source time
    C->>M: tool index.freshness()
    M->>T: freshness(store, utcnow, warn_minutes)
    T->>ST: get index_state record
    M-->>C: last applied time, age in minutes, stale flag, warning
```
