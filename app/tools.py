"""Tools for the event-driven knowledge index. Plain Python; the agents, REST API and MCP server call these.

Time is passed in (`now`), so tests and the demo can run a simulated clock. Each write checks the caller's role.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from app.store import Store
from app.stream import StreamLog

EVENT_FIELDS = ("event_id", "type", "rule_id", "title", "body", "jurisdiction", "published_at")
TOKEN_RE = re.compile(r"[a-z0-9]+")
STOPWORDS = frozenset({"the", "and", "for", "what", "when", "how", "are", "is", "of", "to", "in", "a", "an", "must", "be"})


class KnowledgeError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(moment: datetime) -> str:
    return moment.isoformat()


def parse_time(value: str) -> datetime:
    moment = datetime.fromisoformat(value)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def tokens(text: str) -> set[str]:
    return {t for t in TOKEN_RE.findall(text.lower()) if len(t) > 2 and t not in STOPWORDS}


def require_role(user: dict[str, Any] | None, roles: set[str]) -> dict[str, Any]:
    if user is None:
        raise KnowledgeError(401, "unauthenticated", "unknown user")
    if user["role"] not in roles:
        raise KnowledgeError(403, "forbidden", f"role {user['role']} cannot perform this action")
    return user


def publish_event(store: Store, user: dict[str, Any] | None, event: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """A data engineer publishes a rule-change event to the stream. Producer retries are idempotent."""
    require_role(user, {"data_engineer"})
    return StreamLog(store).publish(event)


def archive_event(store: Store, event: dict[str, Any], now: datetime) -> bool:
    """Every event is archived before it is applied (audit). Returns True when newly archived."""
    if store.get("archive", event["event_id"]) is not None:
        return False
    store.put("archive", {"id": event["event_id"], **event, "archived_at": iso(now)})
    return True


def apply_event(store: Store, event: dict[str, Any], now: datetime) -> bool:
    """Upsert or withdraw a rule in the index. Idempotent: an event applied once is never applied again."""
    if store.get("applied", event["event_id"]) is not None:
        return False
    if event["type"] == "rule_withdrawn":
        rule = store.get("rule", event["rule_id"]) or {"id": event["rule_id"], "title": event["title"], "body": event["body"]}
        rule["status"] = "withdrawn"
    else:
        rule = {"id": event["rule_id"], "title": event["title"], "body": event["body"], "jurisdiction": event["jurisdiction"],
                "status": "active", "source_event_id": event["event_id"], "source_time": event["published_at"],
                "indexed_at": iso(now)}
    store.put("rule", rule)
    store.put("applied", {"id": event["event_id"], "applied_at": iso(now)})
    store.put("index_state", {"id": "main", "last_applied_at": iso(now), "last_source_time": event["published_at"]})
    return True


def run_update(store: Store, now: datetime, limit: int = 100) -> dict[str, Any]:
    """Consume one batch: archive, apply, then move the cursor. Returns counts and the worst event-to-index lag."""
    stream = StreamLog(store)
    records = stream.read(limit)
    applied = duplicates = 0
    lags: list[float] = []
    for rec in records:
        event = {k: rec[k] for k in EVENT_FIELDS}
        archive_event(store, event, now)
        if apply_event(store, event, now):
            applied += 1
            lags.append((now - parse_time(event["published_at"])).total_seconds())
        else:
            duplicates += 1
    if records:
        stream.commit(records[-1]["seq"])
    return {"consumed": len(records), "applied": applied, "duplicates": duplicates,
            "cursor": stream.cursor(), "max_lag_seconds": round(max(lags), 3) if lags else 0.0}


def search_rules(store: Store, query: str, limit: int = 3) -> list[dict[str, Any]]:
    """Active rules that share words with the query. Withdrawn rules never match."""
    q = tokens(query)
    scored = []
    for rule in store.list("rule"):
        if rule["status"] != "active":
            continue
        overlap = q & tokens(rule["title"] + " " + rule["body"])
        if overlap:
            scored.append((len(overlap), rule))
    scored.sort(key=lambda s: (-s[0], s[1]["id"]))
    return [{"rule_id": r["id"], "title": r["title"], "excerpt": r["body"][:200], "jurisdiction": r["jurisdiction"],
             "source_event_id": r["source_event_id"], "source_time": r["source_time"], "score": s}
            for s, r in scored[:limit]]


def freshness(store: Store, now: datetime, warn_minutes: int) -> dict[str, Any]:
    """Index age since the last applied event. Stale (with a warning) when older than warn_minutes or empty."""
    state = store.get("index_state", "main")
    if state is None:
        return {"last_applied_at": None, "age_minutes": None, "stale": True,
                "warning": "The index is empty: no rule-change events have been applied."}
    age = (now - parse_time(state["last_applied_at"])).total_seconds() / 60
    stale = age > warn_minutes
    return {"last_applied_at": state["last_applied_at"], "age_minutes": round(age, 2), "stale": stale,
            "warning": f"The index is {age:.0f} minutes old; rules may be out of date." if stale else None}
