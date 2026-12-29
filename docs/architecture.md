# Architecture

This diagram shows the components of the real-time knowledge service and how they relate. Two plain agents, the update agent and the answer agent, share the tools module, and the tools write to an ordered event log and a rule index. Both the event log and the rule index are PostgreSQL records here, local stand-ins for Amazon Kinesis Data Streams and Amazon OpenSearch Serverless.

```mermaid
flowchart LR
    DE["Data engineer"] --> API["FastAPI app (app/main.py)"]
    AN["Analyst"] --> API
    MC["MCP client"] --> MCP["MCP server (app/mcp_server.py)"]
    API --> UA["UpdateAgent (app/agent.py)"]
    API --> AA["AnswerAgent (app/agent.py)"]
    API --> T["Tools (app/tools.py)"]
    MCP --> T
    UA --> T
    AA --> T
    AA --> CO["Composer (app/llm.py)"]
    CO -.-> BR["BedrockComposer, optional Amazon Bedrock Converse"]
    T --> SL["StreamLog (app/stream.py)"]
    T --> ST["Store (app/store.py)"]
    SL --> ST
    ST --> PG[("PostgreSQL records: stream, archive, applied, rule, index_state")]
```
