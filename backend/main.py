"""The UnderCover backend: the API under /api, and the dashboard once it is built."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI
from mangum import Mangum
from sqlalchemy import inspect

from backend import (
    agent_api,
    auth,
    claims,
    configuration,
    dashboard,
    evaluations,
    payout,
    records,
    rounds,
    runs,
    screening,
    settings,
    starts,
    work,
)
from backend.db import ROOT, engine
from backend.seed import seed

open_routes = APIRouter()


@open_routes.get("/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


ROUTERS = (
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
    starts.handler_routes,
    work.agent_routes,
    open_routes,
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Seed the database on startup when it has no claims table yet."""
    if not inspect(engine()).has_table("claims"):
        seed(engine())
    yield


def create_app(folder: Path) -> FastAPI:
    """Build the app, with the dashboard when its build is in the folder."""
    built = folder.is_dir()
    # FastAPI's own pages would show every operation at the app's public address.
    own_pages = None if built else "/openapi.json"
    app = FastAPI(title="UnderCover", lifespan=lifespan, openapi_url=own_pages)
    for routes in ROUTERS:
        app.include_router(routes, prefix="/api")
    if built:
        dashboard.serve(app, folder)
    return app


app = create_app(ROOT / dashboard.BUILD)
# On Lambda the startup hook is off, so nothing there seeds the database.
handler = Mangum(app, lifespan="off")
