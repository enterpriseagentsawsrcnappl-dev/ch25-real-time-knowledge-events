# Agentic flow

This state diagram shows the batch loop of `UpdateAgent.run_once`, which runs `run_update` for one batch. Each event is archived before it is applied, and the cursor moves only after the whole batch is archived and applied. A crash before the commit therefore replays the batch, and the applied record keeps a replayed event from being applied twice. `AnswerAgent` has no loop: it checks freshness, searches rules, and answers once.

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
