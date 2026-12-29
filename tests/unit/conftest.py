from datetime import UTC, datetime, timedelta

import pytest

from app.agent import AnswerAgent, UpdateAgent
from app.config import Settings
from app.llm import OfflineComposer
from app.seed import seed
from app.store import MemoryStore
from app.stream import StreamLog
from app.tools import iso

T0 = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)


@pytest.fixture
def settings():
    return Settings(model_provider="offline", warn_minutes=30)


@pytest.fixture
def store():
    s = MemoryStore()
    seed(s, now=T0)
    return s


@pytest.fixture
def clock():
    return T0


@pytest.fixture
def updater(store, settings):
    return UpdateAgent(store, settings)


@pytest.fixture
def answerer(store, settings):
    return AnswerAgent(store, OfflineComposer(), settings)


def make_event(i: int, published: datetime, kind: str = "rule_changed") -> dict:
    return {"event_id": f"EVT-T{i:05d}", "type": kind, "rule_id": f"RULE-T{i % 7}", "title": f"Test rule {i % 7} margin",
            "body": f"Synthetic test rule number {i % 7} about margin settlement windows.", "jurisdiction": "SYN-T",
            "published_at": iso(published)}


def publish(store, event):
    return StreamLog(store).publish(event)
