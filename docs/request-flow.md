# Request flow

This diagram follows one analyst question from the REST API through the answer agent, the tools and the store, and back as a response. The caller is identified from the `X-User-Id` header before the agent runs. The answer always includes the index freshness, and the answer is built only from active rules.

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
