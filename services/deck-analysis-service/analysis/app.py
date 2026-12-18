"""analysis HTTP app: deck analysis, stored results, focus graphs and card tags.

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
from mtg_common.analysis_models import AnalyseRequest, DeckAnalysis, FocusGraph

from analysis import rules as rules_module
from analysis import service, synergy, tagging
from analysis.cards import UnknownCardError

log = logging.getLogger("analysis.app")

RULES = rules_module.load()
WEIGHTS = rules_module.load_power_weights()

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
def get_analysis(deck_version_id: int, conn=Depends(get_conn)) -> DeckAnalysis:
    analysis = service.get_analysis(conn, deck_version_id)
    # A result made with an older rules file counts as missing, so the api re-analyses the deck
    # on its next read and an edited config/rules/keywords.yaml shows up without any manual step.
    if analysis is None or analysis.rules_version != RULES.version:
        raise HTTPException(404, detail=NOT_ANALYSED)
    return analysis


@app.get("/analysis/{deck_version_id}/focus", response_model=FocusGraph)
def get_focus(
    deck_version_id: int,
    oracle_id: str,
    depth: int = Query(1, ge=1, le=2),
    conn=Depends(get_conn),
) -> FocusGraph:
    analysis = service.get_analysis(conn, deck_version_id)
    if analysis is None:
        raise HTTPException(404, detail=NOT_ANALYSED)
    cards = service.deck_cards_from_result(analysis)
    try:
        return synergy.focus(cards, analysis.edges, oracle_id, depth)
    except KeyError as e:
        raise HTTPException(404, detail=NOT_IN_GRAPH) from e


class PurgeRequest(BaseModel):
    deck_version_ids: list[int]


@app.post("/purge")
def purge_analyses(request: PurgeRequest, conn=Depends(get_conn)) -> dict:
    deleted = conn.execute(
        "DELETE FROM analysis.deck_analysis WHERE deck_version_id = ANY(%s)", (request.deck_version_ids,)
    ).rowcount
    conn.commit()
    return {"deleted": deleted}


@app.get("/cards/{oracle_id}/tags")
def get_card_tags(oracle_id: str, conn=Depends(get_conn)) -> dict:
    tags = tagging.tags_for(conn, [oracle_id], RULES)[oracle_id]
    return {
        "oracle_id": oracle_id,
        "rules_version": RULES.version,
        "tags": [service.tag_model(t).model_dump(mode="json") for t in tags],
    }


@app.post("/tags/rebuild")
def rebuild_tags(conn=Depends(get_conn)) -> dict:
    result = tagging.rebuild(conn, RULES)
    conn.commit()
    return result
