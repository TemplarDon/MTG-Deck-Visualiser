"""HTTP API: POST /runs starts a run in the background and returns 409 while one is running. No network."""

from fastapi.testclient import TestClient

from mtg_common import db
from ingest import app as app_module
from ingest import runner


def test_runs_endpoint(monkeypatch):
    url = db.test_database_url()
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("INGEST_SCHEDULER", "off")
    calls = []
    monkeypatch.setattr(runner, "run", lambda **kwargs: calls.append(kwargs))

    conn = db.connect(url)
    conn.execute("DELETE FROM ingest.ingest_runs")
    conn.commit()
    conn.close()

    # No "with" block, so the lifespan (scheduler) does not start.
    client = TestClient(app_module.app)
    first = client.post("/runs", json={"source": "scryfall"})
    assert first.status_code == 202
    body = first.json()
    assert body["status"] == "running"
    assert body["source"] == "scryfall"
    assert body["trigger"] == "api"

    second = client.post("/runs", json={})
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "run_in_progress"

    latest = client.get("/runs/latest")
    assert latest.status_code == 200
    assert latest.json()["id"] == body["id"]
