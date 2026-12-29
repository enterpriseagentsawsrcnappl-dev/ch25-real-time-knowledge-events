"""Two plain loops (no LangGraph: there is no approval gate or branching workflow).

UpdateAgent consumes one batch of events: archive, apply, commit the cursor.
AnswerAgent answers from active rules, always reporting the newest source time and the index staleness.
Neither agent can change what the other reads; both use the tools in tools.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.config import Settings
from app.llm import Composer
from app.store import Store
from app.tools import freshness, run_update, search_rules


@dataclass
class Answer:
    answer: str | None
    citations: list[dict[str, Any]] = field(default_factory=list)
    newest_source_time: str | None = None
    stale: bool = True
    warning: str | None = None
    reason: str = ""
    trace: list[str] = field(default_factory=list)


class UpdateAgent:
    def __init__(self, store: Store, settings: Settings) -> None:
        self._store = store
        self._settings = settings

    def run_once(self, now: datetime, limit: int = 100) -> dict[str, Any]:
        result = run_update(self._store, now, limit)
        result["trace"] = [f"consumed:{result['consumed']}", f"applied:{result['applied']}",
                           f"duplicates:{result['duplicates']}", f"cursor:{result['cursor']}"]
        return result


class AnswerAgent:
    def __init__(self, store: Store, composer: Composer, settings: Settings) -> None:
        self._store = store
        self._composer = composer
        self._settings = settings

    def answer(self, question: str, now: datetime) -> Answer:
        trace: list[str] = []
        state = freshness(self._store, now, self._settings.warn_minutes)
        trace.append(f"freshness:stale={state['stale']}")
        hits = search_rules(self._store, question)
        trace.append(f"rules:{len(hits)}")
        if not hits:
            return Answer(None, stale=state["stale"], warning=state["warning"], reason="no active rule matches", trace=trace)
        best = hits[0]
        text = self._composer.phrase(question, best["title"], best["excerpt"])
        newest = max(h["source_time"] for h in hits)
        return Answer(f"{text} (source time {newest})", citations=hits, newest_source_time=newest,
                      stale=state["stale"], warning=state["warning"], reason="answered from active rules", trace=trace)
