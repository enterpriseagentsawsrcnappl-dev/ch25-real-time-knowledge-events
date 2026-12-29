"""HTTP API for real-time knowledge events. Swagger UI at /docs, OpenAPI at /openapi.json.

Identity comes from the X-User-Id header set by the gateway; the role comes from the user record.
Event time is supplied by the producer; the server records its own clock for index and archive times.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import Depends, FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import mcp_server
from app.agent import AnswerAgent, UpdateAgent
from app.config import Settings, get_settings
from app.llm import build_composer
from app.seed import seed
from app.store import Store, build_store
from app.tools import KnowledgeError, freshness, publish_event, require_role, utcnow, iso, search_rules

app = FastAPI(
    title="Real-Time Knowledge Updates from Events (ch25)",
    version="0.1.0",
    description="Rule-change events update an index within minutes; answers show the newest source time and warn "
                "when the index is older than 30 minutes. Every event is archived. Synthetic rules only. "
                "PRD: PRD-CH25-REAL-TIME-KNOWLEDGE-EVENTS.",
)


class EventIn(BaseModel):
    event_id: str = Field(min_length=3, max_length=60, examples=["EVT-1001"])
    type: Literal["rule_changed", "rule_withdrawn"]
    rule_id: str = Field(min_length=3, max_length=60, examples=["RULE-SYN-010"])
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=3, max_length=1000)
    jurisdiction: str = Field(min_length=2, max_length=20)
    published_at: datetime = Field(description="When the source published the change (ISO 8601).")


class EventOut(BaseModel):
    event_id: str
    seq: int
    duplicate: bool


class UpdateOut(BaseModel):
    consumed: int
    applied: int
    duplicates: int
    cursor: int
    max_lag_seconds: float
    trace: list[str]


class QuestionIn(BaseModel):
    question: str = Field(min_length=1, max_length=500, examples=["What is the margin call settlement window?"])


class CitationOut(BaseModel):
    rule_id: str
    title: str
    excerpt: str
    jurisdiction: str
    source_event_id: str
    source_time: str
    score: int


class AnswerOut(BaseModel):
    answer: str | None
    citations: list[CitationOut]
    newest_source_time: str | None
    stale: bool
    warning: str | None
    reason: str
    trace: list[str]


class FreshnessOut(BaseModel):
    last_applied_at: str | None
    age_minutes: float | None
    stale: bool
    warning: str | None


class RuleOut(BaseModel):
    rule_id: str
    title: str
    excerpt: str
    jurisdiction: str
    source_event_id: str
    source_time: str
    score: int


class ErrorOut(BaseModel):
    code: str
    message: str


_state: dict[str, Any] = {}


def get_store() -> Store:
    return _state["store"]


def current_user(request: Request) -> dict[str, Any]:
    user_id = request.headers.get("X-User-Id")
    if not user_id:
        raise KnowledgeError(401, "unauthenticated", "X-User-Id header is required")
    user = get_store().get("user", user_id)
    if user is None:
        raise KnowledgeError(401, "unauthenticated", "unknown user")
    return user


@app.on_event("startup")
def startup() -> None:
    settings: Settings = get_settings()
    store = build_store(settings.database_url)
    seed(store)
    _state.update(store=store, settings=settings, update=UpdateAgent(store, settings),
                  answer=AnswerAgent(store, build_composer(settings), settings))
    mcp_server.bind(store)


@app.exception_handler(KnowledgeError)
async def knowledge_error(request: Request, exc: KnowledgeError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})


@app.get("/health/live", tags=["health"], summary="Liveness probe")
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"], summary="Readiness probe")
def ready() -> dict[str, str]:
    return {"status": "ok", "store": "postgres" if get_settings().database_url else "memory"}


@app.post("/v1/events", response_model=EventOut, status_code=202, tags=["events"],
          summary="Publish a rule-change event to the stream (data engineers)",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def publish(body: EventIn, user: dict[str, Any] = Depends(current_user)) -> EventOut:
    event = body.model_dump()
    event["published_at"] = iso(body.published_at if body.published_at.tzinfo else body.published_at.replace(tzinfo=utcnow().tzinfo))
    record, duplicate = publish_event(get_store(), user, event)
    return EventOut(event_id=record["event_id"], seq=record["seq"], duplicate=duplicate)


@app.post("/v1/updates/run", response_model=UpdateOut, tags=["events"],
          summary="Consume one batch: archive, apply to the index, advance the cursor (data engineers)",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def run_update(limit: int = Query(default=100, ge=1, le=500), user: dict[str, Any] = Depends(current_user)) -> UpdateOut:
    require_role(user, {"data_engineer"})
    return UpdateOut(**_state["update"].run_once(utcnow(), limit))


@app.post("/v1/questions", response_model=AnswerOut, tags=["questions"],
          summary="Ask about current rules; the answer shows the newest source time and any staleness warning",
          responses={401: {"model": ErrorOut}})
def ask(body: QuestionIn, user: dict[str, Any] = Depends(current_user)) -> AnswerOut:
    result = _state["answer"].answer(body.question, utcnow())
    return AnswerOut(answer=result.answer, citations=[CitationOut(**c) for c in result.citations],
                     newest_source_time=result.newest_source_time, stale=result.stale, warning=result.warning,
                     reason=result.reason, trace=result.trace)


@app.get("/v1/freshness", response_model=FreshnessOut, tags=["index"],
         summary="How old the index is and whether it is stale (warns after 30 minutes)",
         responses={401: {"model": ErrorOut}})
def get_freshness(user: dict[str, Any] = Depends(current_user)) -> FreshnessOut:
    return FreshnessOut(**freshness(get_store(), utcnow(), _state["settings"].warn_minutes))


@app.get("/v1/rules", response_model=list[RuleOut], tags=["index"],
         summary="Active rules matching a query", responses={401: {"model": ErrorOut}})
def rules(q: str = Query(min_length=2, max_length=200), user: dict[str, Any] = Depends(current_user)) -> list[RuleOut]:
    return [RuleOut(**r) for r in search_rules(get_store(), q)]


@app.get("/v1/archive", tags=["audit"], summary="Every archived event, for audit (compliance officers)",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def archive(user: dict[str, Any] = Depends(current_user)) -> list[dict[str, Any]]:
    require_role(user, {"compliance_officer"})
    return get_store().list("archive")
