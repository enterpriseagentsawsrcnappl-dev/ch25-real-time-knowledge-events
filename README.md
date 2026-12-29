# ch25: Real-Time Knowledge Updates from Events

A financial-markets operations assistant whose knowledge stays current. Regulatory and market rule-change events
are published to an ordered stream. An update agent consumes a batch, archives every event for audit, applies
it to the rule index, and only then commits its cursor, so a crash replays events rather than losing them.
An answer agent answers from active rules and always reports the newest source time and whether the index is
stale (a warning after 30 minutes). All data is synthetic.

## Architecture and flow diagrams

### Architecture

Full description: [docs/architecture.md](docs/architecture.md)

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

### Request flow

Full description: [docs/request-flow.md](docs/request-flow.md)

```mermaid
sequenceDiagram
    participant A as Analyst
    participant API as FastAPI (app/main.py)
    participant AA as AnswerAgent (app/agent.py)
    participant T as Tools (app/tools.py)
    participant CO as Composer (app/llm.py)
    participant ST as Store (app/store.py)
    A->>API: POST /v1/questions with X-User-Id
    API->>API: current_user checks the header and user record
    API->>AA: answer(question, now)
    AA->>T: freshness(store, now, warn_minutes)
    T->>ST: get index_state record
    AA->>T: search_rules(question)
    T->>ST: list rule records, active only
    alt no active rule matches
        AA-->>API: Answer with reason no active rule matches
    else rule matches
        AA->>CO: phrase(question, title, excerpt)
        AA-->>API: Answer with citations, newest source time, stale flag, warning
    end
    API-->>A: AnswerOut JSON
```

### Agentic flow

Full description: [docs/agentic-flow.md](docs/agentic-flow.md)

```mermaid
stateDiagram-v2
    [*] --> Consuming
    Consuming --> Done: no records after cursor
    Consuming --> Archiving: read up to limit records
    Archiving --> Applying: archive_event
    Applying --> Applied: apply_event, new event
    Applying --> Duplicate: already in applied record
    Applied --> Archiving: next record
    Duplicate --> Archiving: next record
    Archiving --> Committing: batch finished
    Committing --> Done: commit cursor to last seq
    Done --> [*]
```

### MCP and agent invocations

Full description: [docs/mcp-agent-invocations.md](docs/mcp-agent-invocations.md)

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

## Architecture

- `app/agent.py`: two plain loops (no LangGraph: no approval gate or branching workflow).
  - `UpdateAgent`: consume one batch, archive, apply, commit the cursor.
  - `AnswerAgent`: answer from active rules, with the source time and a staleness warning.
  Neither agent can change what the other reads; both use `app/tools.py`.
- `app/stream.py`: the event stream as a durable, ordered log in the store. It stands in for Amazon Kinesis Data
  Streams. `publish` ignores a producer's retry of the same `event_id`. `read` returns events after the consumer's
  cursor. The cursor moves only after a batch is archived and applied.
- `app/tools.py`: plain-Python tools (`publish_event`, `archive_event`, `apply_event`, `run_update`, `search_rules`,
  `freshness`). Each write checks the caller's role. Time is passed in, so tests can run a simulated clock.
- `app/llm.py`: answer-composition adapter. `OfflineComposer` is deterministic (default). `BedrockComposer` calls
  Amazon Bedrock (Converse) only when `EVENTS_MODEL_PROVIDER=bedrock`.
- `app/store.py`: `MemoryStore` for tests, `PostgresStore` (one `records` table, JSONB) for compose. Kinds: user,
  stream, cursor, archive, applied (idempotency), rule (the index), index_state (freshness).
- `app/mcp_server.py`: MCP server (FastMCP) over the same tools.
- `app/main.py`: FastAPI app. The caller comes from the `X-User-Id` header (401 without it or for an unknown user;
  403 when the role is not allowed).

```
data engineer -> POST /v1/events -> stream (ordered log, idempotent)
data engineer -> POST /v1/updates/run -> UpdateAgent -> archive -> apply to index -> commit cursor
analyst -> POST /v1/questions -> AnswerAgent -> active rules + source time + staleness warning
MCP client -> mcp_server -> same tools (rules.search, index.freshness)
```

## Endpoints

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/health/live` | none | Liveness |
| GET | `/health/ready` | none | Readiness, model provider and store in use |
| POST | `/v1/events` | data engineers | Publish a rule-change event to the stream (202; `duplicate` true on a producer retry) |
| POST | `/v1/updates/run` | data engineers | Consume one batch: archive, apply to the index, advance the cursor |
| POST | `/v1/questions` | any known user | Ask about current rules; shows the newest source time and any staleness warning |
| GET | `/v1/freshness` | any known user | How old the index is and whether it is stale (warns after 30 minutes) |
| GET | `/v1/rules` | any known user | Active rules matching a query, with source event and time |
| GET | `/v1/archive` | compliance officers | Every archived event, for audit |

Swagger UI: `/docs`. OpenAPI: `/openapi.json`. Errors use `{"code", "message"}`. The `published_at` field of an
event is required (ISO 8601) and is the source time shown in answers.

## MCP tools

- `rules.search(query, ...)`: active rules with their source event.
- `index.freshness()`: index age and staleness.

## Run with Docker Compose

```
docker compose up --build
curl http://localhost:19025/health/live
open http://localhost:19025/docs
```

Ports: API `19025`, Postgres (pgvector) `25025`. The demo database password is local-only.

## Tests

```
python -m pytest -q tests/unit --cov=app --cov-report=term
```

Measured in this pass: **31 passed**, line coverage **96%** of `app/` (358 statements, 14 missed). The Bedrock
branch is excluded from the target by a `pragma`; the PostgresStore branch is exercised only by the compose check.

Tests cover: the answer shows the newest source time; a stale index adds the warning to every answer; a fresh
index gives no warning; no matching rule means no answer; an event is searchable within five minutes (simulated
clock); no event is lost in a simulated hour; a crash after apply and before commit replays safely; the update
trace counts the batch; publishing is restricted to data engineers; a producer retry is idempotent; every consumed
event is archived; replaying a batch does not apply twice; a withdrawn rule leaves search; freshness warns after
30 minutes; an empty index is stale; lag from publication to index is reported; the API (401, 403 for analysts
publishing, invalid event type, archive for compliance only, OpenAPI); and the MCP tool list and calls.

Acceptance criteria covered offline (simulated clock, synthetic events):
- `test_new_event_is_searchable_within_five_minutes`
- `test_no_event_is_lost_in_a_simulated_hour`
- `test_stale_index_triggers_warning_in_every_answer`
- `test_answer_shows_the_newest_source_time`

## Not exercised

- No test calls AWS. `BedrockComposer` runs only with `EVENTS_MODEL_PROVIDER=bedrock` and AWS credentials.
- Amazon Kinesis Data Streams is stood in for by the ordered log in PostgreSQL. Amazon OpenSearch Serverless is
  stood in for by the rule table. Amazon S3 (archive) is not used; the archive is a PostgreSQL record kind.
  Amazon CloudWatch and AWS Lambda are not used.
- The five-minute and one-hour criteria are checked with a simulated clock, not with real event delivery.
- Load: no sustained-throughput test. p95 event-to-searchable latency on real infrastructure is not measured.
- AWS deployment (infrastructure as code), dashboards and the runbook are not part of this project.

## Docker check (recorded)

Run on this machine with `docker compose up -d --build`, then `docker compose down`:

- `GET /health/live` returned `{"status":"ok"}` (HTTP 200).
- `POST /v1/events` as `u-engineer` (`EVT-DOCK-001`) returned HTTP 202 with `seq` 4 and `duplicate` false.
- `POST /v1/updates/run` as `u-engineer` returned HTTP 200: consumed 1, applied 1, duplicates 0, cursor 4.
  The `max_lag_seconds` value was negative (-25842.8) because the check used a `published_at` of 2026-12-29 09:00Z,
  which is later than the container clock. That is an input artifact of this check, not a measured lag.
- `POST /v1/questions` as `u-analyst` returned HTTP 200 with the answer from the new rule, its source time, and
  `stale` false.
- `GET /v1/freshness` as `u-analyst` returned HTTP 200 with `stale` false.
- A first attempt sent no `published_at` and got HTTP 422 (the field is required). That was a wrong request body in
  the check, not a server fault; the retry above is the valid request.
- `docker compose down` exited 0.
