"""llm HTTP app. Skeleton from step 0: only /health is wired."""

from fastapi import FastAPI

app = FastAPI(title="llm")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
