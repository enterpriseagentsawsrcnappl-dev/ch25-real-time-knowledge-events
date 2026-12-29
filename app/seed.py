"""Demo data: synthetic users and synthetic rule-change events. Rules are invented; nothing is real."""

from __future__ import annotations

from datetime import datetime, timedelta

from app.store import Store
from app.tools import iso, publish_event, run_update, utcnow

USERS = [
    {"id": "u-engineer", "name": "Demo Data Engineer", "role": "data_engineer"},
    {"id": "u-analyst", "name": "Demo Operations Analyst", "role": "analyst"},
    {"id": "u-compliance", "name": "Demo Compliance Officer", "role": "compliance_officer"},
]

EVENTS = [
    {"event_id": "EVT-0001", "type": "rule_changed", "rule_id": "RULE-SYN-001",
     "title": "Trade confirmation reporting deadline",
     "body": "Trade confirmations must be reported within two business days of execution.", "jurisdiction": "SYN-A"},
    {"event_id": "EVT-0002", "type": "rule_changed", "rule_id": "RULE-SYN-002",
     "title": "Margin call settlement window",
     "body": "Margin calls must settle by 14:00 local time on the business day after issue.", "jurisdiction": "SYN-A"},
    {"event_id": "EVT-0003", "type": "rule_changed", "rule_id": "RULE-SYN-003",
     "title": "Fee disclosure before first trade",
     "body": "Fee disclosures must be sent before the first trade in each new product line.", "jurisdiction": "SYN-B"},
]


def seed(store: Store, now: datetime | None = None) -> None:
    if store.list("user"):
        return
    for user in USERS:
        store.put("user", user)
    now = now or utcnow()
    published = now - timedelta(minutes=2)
    for event in EVENTS:
        publish_event(store, store.get("user", "u-engineer"), {**event, "published_at": iso(published)})
    run_update(store, now)
