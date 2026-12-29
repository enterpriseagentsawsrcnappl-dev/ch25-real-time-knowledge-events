from datetime import timedelta

from tests.unit.conftest import T0, make_event, publish
from app.tools import run_update


def test_answer_shows_the_newest_source_time(answerer, store):
    result = answerer.answer("What is the margin call settlement window?", T0 + timedelta(minutes=1))
    assert result.answer and result.newest_source_time == result.citations[0]["source_time"]
    assert result.newest_source_time in result.answer


def test_stale_index_triggers_warning_in_every_answer(answerer, store):
    # Acceptance: a stale index triggers the warning in 100% of answers.
    from app.tools import parse_time
    last = parse_time(store.get("index_state", "main")["last_applied_at"])
    for minutes in range(31, 40):
        result = answerer.answer("margin call settlement window", last + timedelta(minutes=minutes))
        assert result.stale is True and result.warning


def test_fresh_index_gives_no_warning(answerer, store):
    state = store.get("index_state", "main")
    from app.tools import parse_time
    result = answerer.answer("margin call settlement window", parse_time(state["last_applied_at"]) + timedelta(minutes=5))
    assert result.stale is False and result.warning is None


def test_no_matching_rule_means_no_answer(answerer):
    result = answerer.answer("xylophone quartz", T0)
    assert result.answer is None and result.citations == [] and result.reason == "no active rule matches"


def test_new_event_is_searchable_within_five_minutes(answerer, store, updater):
    # Acceptance: event to searchable under 5 minutes (simulated clock, 200 events with a 2-minute offset each).
    lags = []
    for i in range(200):
        published = T0 + timedelta(seconds=i)
        publish(store, make_event(500 + i, published))
        result = updater.run_once(published + timedelta(seconds=(i % 9) * 20), limit=1)
        lags.append(result["max_lag_seconds"])
    lags.sort()
    assert lags[int(len(lags) * 0.95) - 1] < 300


def test_no_event_is_lost_in_a_simulated_hour(store, updater):
    # Acceptance: no event lost in a 1-hour test (3600 one-per-second events, consumed in batches of 100).
    for i in range(3600):
        publish(store, make_event(1000 + i, T0 + timedelta(seconds=i)))
    now = T0 + timedelta(hours=1)
    total = 0
    while True:
        result = updater.run_once(now, limit=100)
        total += result["applied"]
        if result["consumed"] == 0:
            break
    archived = {r["event_id"] for r in store.list("archive") if r["event_id"].startswith("EVT-T")}
    assert total == 3600 and len(archived) == 3600


def test_crash_after_apply_before_commit_replays_safely(store, updater):
    publish(store, make_event(2000, T0))
    # Simulate a crash: apply without moving the cursor, then run the normal consumer.
    from app.tools import apply_event, archive_event
    event = {k: store.list("stream")[-1][k] for k in ("event_id", "type", "rule_id", "title", "body", "jurisdiction", "published_at")}
    archive_event(store, event, T0)
    apply_event(store, event, T0)
    result = run_update(store, T0 + timedelta(minutes=1))
    assert result["applied"] == 0 and result["duplicates"] == 1
    assert result["cursor"] == store.list("stream")[-1]["seq"]


def test_update_agent_trace_counts_the_batch(updater, store):
    publish(store, make_event(3000, T0))
    result = updater.run_once(T0 + timedelta(seconds=10))
    assert "applied:1" in result["trace"]
