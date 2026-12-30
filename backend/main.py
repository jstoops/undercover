"""The UnderCover backend: the API under /api, a router for each part and caller."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import inspect

from backend import (
    agent_api,
    auth,
    claims,
    configuration,
    evaluations,
    payout,
    records,
    rounds,
    runs,
    screening,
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
for routes in (
    agent_api.shared_routes,
    auth.handler_routes,
    claims.agent_routes,
    claims.shared_routes,
    claims.handler_routes,
    configuration.agent_routes,
    configuration.handler_routes,
    evaluations.agent_routes,
    evaluations.handler_routes,
    payout.agent_routes,
    records.agent_routes,
    records.shared_routes,
    records.handler_routes,
    rounds.agent_routes,
    rounds.handler_routes,
    runs.agent_routes,
    runs.handler_routes,
    screening.agent_routes,
    settings.handler_routes,
    work.agent_routes,
):
    app.include_router(routes, prefix="/api")


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}
