"""Event stream as a durable, ordered log in the store. It stands in for Amazon Kinesis Data Streams.

publish() appends an event with a sequence number and ignores a producer's retry of the same event_id.
read() returns events after the consumer's cursor. The cursor moves only after a batch is archived and applied,
so a crash replays events instead of losing them. Lookups are keyed (head pointer, event index, sequence),
so each operation costs the same whatever the log length.
"""

from __future__ import annotations

from typing import Any

from app.store import Store

CURSOR_ID = "update-agent"


def _key(seq: int) -> str:
    return f"{seq:012d}"


class StreamLog:
    def __init__(self, store: Store) -> None:
        self._store = store

    def _head(self) -> int:
        rec = self._store.get("stream_head", "main")
        return rec["seq"] if rec else 0

    def publish(self, event: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """Returns (stream record, duplicate). A retried event_id returns the original record."""
        seen = self._store.get("stream_event", event["event_id"])
        if seen is not None:
            return self._store.get("stream", _key(seen["seq"])) or {}, True
        seq = self._head() + 1
        record = self._store.put("stream", {"id": _key(seq), "seq": seq, **event})
        self._store.put("stream_event", {"id": event["event_id"], "seq": seq})
        self._store.put("stream_head", {"id": "main", "seq": seq})
        return record, False

    def cursor(self) -> int:
        rec = self._store.get("cursor", CURSOR_ID)
        return rec["seq"] if rec else 0

    def read(self, limit: int) -> list[dict[str, Any]]:
        """Up to `limit` records after the cursor, in sequence order."""
        records: list[dict[str, Any]] = []
        seq = self.cursor() + 1
        while len(records) < limit and seq <= self._head():
            rec = self._store.get("stream", _key(seq))
            if rec is not None:
                records.append(rec)
            seq += 1
        return records

    def commit(self, seq: int) -> None:
        self._store.put("cursor", {"id": CURSOR_ID, "seq": seq})
