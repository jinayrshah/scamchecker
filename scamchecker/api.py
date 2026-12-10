"""FastAPI app. Stage 0: health endpoint only."""

from __future__ import annotations

from fastapi import FastAPI

app = FastAPI(title="Scam Checker")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
