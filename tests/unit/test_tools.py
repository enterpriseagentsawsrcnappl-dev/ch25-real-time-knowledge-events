from datetime import timedelta

import pytest

from app import tools
from app.tools import KnowledgeError, apply_event, archive_event, freshness, publish_event, run_update, search_rules
from tests.unit.conftest import T0, make_event, publish


def test_publish_is_restricted_to_data_engineers(store):
    with pytest.raises(KnowledgeError) as err:
        publish_event(store, store.get("user", "u-analyst"), make_event(1, T0))
    assert err.value.status == 403


def test_producer_retry_of_the_same_event_is_idempotent(store):
    first, dup1 = publish_event(store, store.get("user", "u-engineer"), make_event(2, T0))
    second, dup2 = publish_event(store, store.get("user", "u-engineer"), make_event(2, T0))
    assert not dup1 and dup2 and first["seq"] == second["seq"]


def test_every_consumed_event_is_archived(store):
    before = len(store.list("archive"))
    for i in range(3):
        publish(store, make_event(100 + i, T0))
    run_update(store, T0 + timedelta(minutes=1))
    assert len(store.list("archive")) == before + 3


def test_replaying_a_batch_does_not_apply_twice(store):
    publish(store, make_event(200, T0))
    run_update(store, T0 + timedelta(minutes=1))
    apply_event(store, make_event(200, T0), T0 + timedelta(minutes=2))
    assert store.get("applied", "EVT-T00200") is not None
    assert archive_event(store, make_event(200, T0), T0) is False


def test_withdrawn_rule_leaves_search(store):
    publish(store, make_event(300, T0))
    run_update(store, T0 + timedelta(minutes=1))
    assert any(r["rule_id"] == "RULE-T6" for r in search_rules(store, "margin settlement"))
    withdraw = {**make_event(301, T0, kind="rule_withdrawn"), "rule_id": "RULE-T6"}
    publish(store, withdraw)
    run_update(store, T0 + timedelta(minutes=2))
    assert all(r["rule_id"] != "RULE-T6" for r in search_rules(store, "margin settlement"))


def test_search_cites_source_event_and_time(store):
    hit = search_rules(store, "margin call settlement window")[0]
    assert hit["source_event_id"] == "EVT-0002" and hit["source_time"]


def test_freshness_warns_after_thirty_minutes(store):
    last = store.get("index_state", "main")["last_applied_at"]
    from app.tools import parse_time
    fresh_at = parse_time(last) + timedelta(minutes=29)
    stale_at = parse_time(last) + timedelta(minutes=31)
    assert freshness(store, fresh_at, 30)["stale"] is False
    state = freshness(store, stale_at, 30)
    assert state["stale"] is True and "minutes old" in state["warning"]


def test_empty_index_is_stale(store=None):
    from app.store import MemoryStore
    state = freshness(MemoryStore(), T0, 30)
    assert state["stale"] and state["age_minutes"] is None


def test_update_reports_lag_from_publication_to_index():
    from app.store import MemoryStore
    s = MemoryStore()
    publish(s, make_event(400, T0))
    result = run_update(s, T0 + timedelta(seconds=45))
    assert result["applied"] == 1 and result["max_lag_seconds"] == 45.0


def test_tools_module_exposes_the_event_contract():
    assert "event_id" in tools.EVENT_FIELDS and "published_at" in tools.EVENT_FIELDS
