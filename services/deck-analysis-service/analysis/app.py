"""analysis HTTP app: deck analysis, stored results, focus graphs, card tags and card search.

Errors always use the shape {"error": {"code", "message"}} (see contracts/common.yaml).
"""

import logging
import threading
from collections.abc import Iterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from mtg_common import db as mtg_db
from mtg_common.analysis_models import (
    AnalyseRequest,
    BalanceCards,
    CardSearchRequest,
    CardSearchResult,
    DeckAnalysis,
    DeckBalance,
    EngineSuggestions,
    FocusGraph,
    OracleTagList,
    WhatIfRequest,
    WhatIfResult,
)

from analysis import rules as rules_module
from analysis import balance, oracle_tags, search, service, suggest, synergy, tagging, what_if
from analysis.cards import UnknownCardError

log = logging.getLogger("analysis.app")

RULES = rules_module.load()
WEIGHTS = rules_module.load_power_weights()
rules_module.check_required(RULES)
rules_module.load_thresholds()
rules_module.load_suggestion_rules()
rules_module.analysis_version()  # fix the version to the files read at startup

NOT_ANALYSED = "This deck version hasn't been analysed yet."
NOT_IN_GRAPH = "That card isn't in this deck's synergy graph."

STATUS_CODES = {404: "not_found", 422: "validation_failed", 503: "service_unavailable"}


def error_response(status: int, code: str, message: str) -> JSONResponse:
    """A JSON error in the shared error shape."""
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def build_tags_in_background() -> None:
    """Build the baseline tags on startup. Logs and carries on if the database is not ready."""
    try:
        conn = mtg_db.connect()
        try:
            service.ensure_tags(conn, RULES)
        finally:
            conn.close()
    except Exception:  # the app must still start; /analyse retries ensure_tags per request
        log.exception("startup tag build failed; it will be retried on the next /analyse")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    threading.Thread(target=build_tags_in_background, daemon=True).start()
    yield


app = FastAPI(title="analysis", lifespan=lifespan)


def get_conn() -> Iterator:
    """One database connection per request, closed afterwards."""
    conn = mtg_db.connect()
    try:
        yield conn
    finally:
        conn.close()


@app.exception_handler(StarletteHTTPException)
async def http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = STATUS_CODES.get(exc.status_code, "internal")
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return error_response(exc.status_code, code, message)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    parts = []
    for err in exc.errors():
        where = ".".join(str(p) for p in err["loc"] if p not in ("body", "query", "path"))
        parts.append(f"{where}: {err['msg']}" if where else err["msg"])
    return error_response(422, "validation_failed", "; ".join(parts) or "Invalid request.")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/analyse", response_model=DeckAnalysis)
def analyse_deck(request: AnalyseRequest, conn=Depends(get_conn)) -> DeckAnalysis:
    service.ensure_tags(conn, RULES)
    try:
        return service.analyse(conn, request, RULES, WEIGHTS)
    except UnknownCardError as e:
        raise HTTPException(422, detail=f"Unknown card ids: {', '.join(e.missing_ids)}") from e


@app.get("/analysis/{deck_version_id}", response_model=DeckAnalysis)
def get_analysis(deck_version_id: int, extra_turn_threshold: int | None = None,
                 conn=Depends(get_conn)) -> DeckAnalysis:
    # An out-of-date result counts as missing, so the api analyses the deck again on its next read.
    analysis = service.get_analysis(conn, deck_version_id, extra_turn_threshold)
    if analysis is None:
        raise HTTPException(404, detail=NOT_ANALYSED)
    return analysis


@app.get("/analysis/{deck_version_id}/focus", response_model=FocusGraph)
def get_focus(
    deck_version_id: int,
    oracle_id: str,
    depth: int = Query(1, ge=1, le=2),
    extra_turn_threshold: int | None = None,
    conn=Depends(get_conn),
) -> FocusGraph:
    analysis = service.get_analysis(conn, deck_version_id, extra_turn_threshold)
    if analysis is None:
        raise HTTPException(404, detail=NOT_ANALYSED)
    cards = service.deck_cards_from_result(analysis)
    try:
        return synergy.focus(cards, analysis.edges, oracle_id, depth)
    except KeyError as e:
        raise HTTPException(404, detail=NOT_IN_GRAPH) from e


@app.get("/analysis/{deck_version_id}/suggestions/engine", response_model=EngineSuggestions)
def get_engine_suggestions(
    deck_version_id: int,
    target_bracket: int | None = Query(None, ge=1, le=5),
    extra_turn_threshold: int | None = Query(None, ge=1),
    conn=Depends(get_conn),
) -> EngineSuggestions:
    analysis = service.get_analysis(conn, deck_version_id, extra_turn_threshold)
    if analysis is None:
        raise HTTPException(404, detail=NOT_ANALYSED)
    combos = service.matched_combos(conn, [c.oracle_id for c in analysis.cards if c.board.value != "maybe"])
    return suggest.engine_suggestions(conn, analysis, combos, RULES, target_bracket, extra_turn_threshold)


@app.get("/analysis/{deck_version_id}/balance", response_model=DeckBalance)
def get_balance(
    deck_version_id: int,
    extra_turn_threshold: int | None = Query(None, ge=1),
    conn=Depends(get_conn),
) -> DeckBalance:
    analysis = service.get_analysis(conn, deck_version_id, extra_turn_threshold)
    if analysis is None:
        raise HTTPException(404, detail=NOT_ANALYSED)
    return balance.deck_balance(conn, analysis, RULES)


@app.get("/analysis/{deck_version_id}/balance/cards", response_model=BalanceCards)
def get_balance_cards(
    deck_version_id: int,
    trial: str = Query("", max_length=8000),
    target_bracket: int | None = Query(None, ge=1, le=5),
    extra_turn_threshold: int | None = Query(None, ge=1),
    conn=Depends(get_conn),
) -> BalanceCards:
    analysis = service.get_analysis(conn, deck_version_id, extra_turn_threshold)
    if analysis is None:
        raise HTTPException(404, detail=NOT_ANALYSED)
    combos = service.matched_combos(conn, [c.oracle_id for c in analysis.cards if c.board.value != "maybe"])
    ready = search.prepared(conn, analysis, RULES)
    return balance.balance_cards(conn, analysis, combos, ready, [t for t in trial.split(",") if t], target_bracket,
                                 extra_turn_threshold)


@app.post("/analysis/{deck_version_id}/what-if", response_model=WhatIfResult)
def post_what_if(deck_version_id: int, request: WhatIfRequest, conn=Depends(get_conn)) -> WhatIfResult:
    analysis = service.get_analysis(conn, deck_version_id, request.settings.extra_turn_threshold)
    if analysis is None:
        raise HTTPException(404, detail=NOT_ANALYSED)
    try:
        return what_if.compare(conn, analysis, request, RULES, WEIGHTS)
    except what_if.ChangeError as e:
        raise HTTPException(422, detail=str(e)) from e
    except UnknownCardError as e:
        raise HTTPException(422, detail=f"Unknown card ids: {', '.join(e.missing_ids)}") from e


@app.post("/analysis/{deck_version_id}/search", response_model=CardSearchResult)
def post_search(deck_version_id: int, request: CardSearchRequest, conn=Depends(get_conn)) -> CardSearchResult:
    analysis = service.get_analysis(conn, deck_version_id, request.extra_turn_threshold)
    if analysis is None:
        raise HTTPException(404, detail=NOT_ANALYSED)
    combos = service.matched_combos(conn, [c.oracle_id for c in analysis.cards if c.board.value != "maybe"])
    try:
        return search.search(conn, analysis, combos, request, RULES)
    except search.SearchError as e:
        raise HTTPException(422, detail=str(e)) from e


@app.get("/oracle-tags", response_model=OracleTagList)
def get_oracle_tags(q: str = Query(..., min_length=1, max_length=200), limit: int = Query(10, ge=1, le=25),
                    conn=Depends(get_conn)) -> OracleTagList:
    return OracleTagList(tags=oracle_tags.find(conn, q, limit))


class PurgeRequest(BaseModel):
    deck_version_ids: list[int]


@app.post("/purge")
def purge_analyses(request: PurgeRequest, conn=Depends(get_conn)) -> dict:
    deleted = conn.execute(
        "DELETE FROM analysis.deck_analysis WHERE deck_version_id = ANY(%s)", (request.deck_version_ids,)
    ).rowcount
    conn.commit()
    return {"deleted": deleted}


@app.post("/tags/rebuild")
def rebuild_tags(conn=Depends(get_conn)) -> dict:
    result = tagging.rebuild(conn, RULES)
    conn.commit()
    return result
