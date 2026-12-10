"""ingest HTTP app: health, start a run, read the latest run. Starts the weekly scheduler on startup.

Set INGEST_SCHEDULER=off to run the API without the scheduler.
"""

from __future__ import annotations

import os
import threading
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from psycopg.rows import dict_row

from mtg_common.db import connect
from mtg_common.ingest_models import IngestRun
from ingest import runner, scheduler


class RunRequest(BaseModel):
    source: Literal["scryfall", "tags", "spellbook", "all"] = "all"
    force: bool = False


def _error(status: int, code: str, message: str) -> JSONResponse:
    """Error body in the shape of contracts/common.yaml#/components/schemas/Error."""
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


@asynccontextmanager
async def lifespan(app: FastAPI):
    sched = scheduler.start() if os.environ.get("INGEST_SCHEDULER", "on") != "off" else None
    yield
    if sched is not None:
        sched.shutdown(wait=False)


app = FastAPI(title="ingest", lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/runs", status_code=202, response_model=IngestRun, responses={409: {"description": "A run is already going"}})
def start_run_endpoint(body: RunRequest = RunRequest()):
    """Start an ingest in the background. Returns 409 when the latest run is still running."""
    conn = connect()
    try:
        run_id = runner.start_if_idle(body.source, "api", conn)
        if run_id is None:
            return _error(409, "run_in_progress", "an ingest run is already going")
        row = runner.get_run(conn, run_id)
    finally:
        conn.close()
    threading.Thread(
        target=runner.run,
        kwargs={"source": body.source, "force": body.force, "trigger": "api", "run_id": run_id},
        daemon=True,
    ).start()
    return IngestRun(**row)


@app.get("/runs/latest", response_model=IngestRun, responses={404: {"description": "No run yet"}})
def latest_run_endpoint():
    conn = connect()
    try:
        row = runner.latest_run(conn)
    finally:
        conn.close()
    if row is None:
        return _error(404, "not_found", "no ingest run yet")
    return IngestRun(**row)
