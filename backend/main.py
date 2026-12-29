"""The UnderCover backend: the API under /api, one router for each part."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import inspect

from backend import (
    auth,
    claims,
    configuration,
    evaluations,
    payout,
    records,
    rounds,
    runs,
    settings,
    work,
)
from backend.db import engine
from backend.seed import seed


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Seed the database on startup when it has no claims table yet."""
    if not inspect(engine()).has_table("claims"):
        seed(engine())
    yield


app = FastAPI(title="UnderCover", lifespan=lifespan)
for part in (
    auth,
    claims,
    configuration,
    evaluations,
    payout,
    records,
    rounds,
    runs,
    settings,
    work,
):
    app.include_router(part.router, prefix="/api")


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}
