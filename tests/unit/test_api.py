from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import AnswerAgent, UpdateAgent
from app.config import Settings
from app.llm import OfflineComposer
from app.seed import seed
from app.store import MemoryStore


@pytest.fixture
def client():
    store = MemoryStore()
    seed(store)
    settings = Settings()
    main._state.update(store=store, settings=settings, update=UpdateAgent(store, settings),
                       answer=AnswerAgent(store, OfflineComposer(), settings))
    return TestClient(main.app)


def h(uid):
    return {"X-User-Id": uid}


def event(i, kind="rule_changed"):
    return {"event_id": f"EVT-A{i:04d}", "type": kind, "rule_id": "RULE-SYN-900", "title": "API test margin rule",
            "body": "Synthetic margin rule published through the API.", "jurisdiction": "SYN-A",
            "published_at": datetime(2026, 6, 1, 8, 0, tzinfo=UTC).isoformat()}


def test_health(client):
    assert client.get("/health/live").json() == {"status": "ok"}


def test_missing_identity_is_unauthenticated(client):
    assert client.get("/v1/freshness").json()["code"] == "unauthenticated"


def test_analyst_cannot_publish_events(client):
    assert client.post("/v1/events", json=event(1), headers=h("u-analyst")).status_code == 403


def test_publish_then_run_update_applies_the_event(client):
    r = client.post("/v1/events", json=event(2), headers=h("u-engineer"))
    assert r.status_code == 202 and r.json()["duplicate"] is False
    body = client.post("/v1/updates/run", headers=h("u-engineer")).json()
    assert body["applied"] == 1 and body["cursor"] >= r.json()["seq"]


def test_duplicate_publish_is_reported(client):
    client.post("/v1/events", json=event(3), headers=h("u-engineer"))
    assert client.post("/v1/events", json=event(3), headers=h("u-engineer")).json()["duplicate"] is True


def test_invalid_event_type_is_rejected(client):
    assert client.post("/v1/events", json=event(4, kind="rule_deleted"), headers=h("u-engineer")).status_code == 422


def test_question_returns_answer_with_source_time(client):
    body = client.post("/v1/questions", json={"question": "margin call settlement window"}, headers=h("u-analyst")).json()
    assert body["answer"] and body["newest_source_time"] and body["citations"]


def test_freshness_endpoint_reports_age(client):
    body = client.get("/v1/freshness", headers=h("u-analyst")).json()
    assert body["stale"] is False and body["age_minutes"] is not None


def test_archive_is_for_compliance_officers_only(client):
    assert client.get("/v1/archive", headers=h("u-analyst")).status_code == 403
    assert len(client.get("/v1/archive", headers=h("u-compliance")).json()) >= 3


def test_openapi_documents_every_route(client):
    spec = client.get("/openapi.json").json()
    for path in ("/v1/events", "/v1/updates/run", "/v1/questions", "/v1/freshness", "/v1/rules", "/v1/archive"):
        assert path in spec["paths"]
        assert all("summary" in op and "tags" in op for op in spec["paths"][path].values())
