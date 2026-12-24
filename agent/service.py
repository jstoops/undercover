"""The agent's web service: dispatches, evaluations and paying signed-off claims.

uv run -m agent.service starts it, and the backend calls it.
"""

import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from threading import Lock

import uvicorn
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException
from pydantic import BaseModel

from agent import api, dispatcher, harness

HOST, PORT = "127.0.0.1", 8002
STOP_SECONDS = 1


class DispatchInput(BaseModel):
    """How many claim agents to work at once."""

    agents: int


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Mark a run that an earlier service left running as stopped."""
    api.stop_runs()
    yield


class EvaluationInput(DispatchInput):
    """Which labelled claims to work, and whether to work just the tiny ones."""

    claim_set: str
    tiny: bool


def create_app(claims: harness.ClaimAgent) -> FastAPI:
    """Build the service around the claim agent it runs."""
    app = FastAPI(title="The UnderCover Agent", lifespan=lifespan)
    running = app.state.running = Lock()

    def begin(start: Callable[[], api.Json], background: BackgroundTasks) -> None:
        """Start a run and work it, after answering; refuse while one is going."""
        if not running.acquire(blocking=False):
            raise HTTPException(409, "A dispatch or an evaluation is already running")
        background.add_task(work, start)

    def work(start: Callable[[], api.Json]) -> None:
        """Work a run to its end; one that breaks off is marked stopped."""
        try:
            dispatcher.work_run(start(), claims)
        except Exception:
            api.stop_runs()
            raise
        finally:
            running.release()

    @app.post("/claims/{claim_id}/resume", operation_id="resume_claim", status_code=202)
    def resume_claim(claim_id: str, background: BackgroundTasks) -> dict[str, str]:
        """Pick a signed-off claim back up, after answering."""
        background.add_task(claims.pay_signed_off, claim_id)
        return {"claim_id": claim_id}

    @app.post("/dispatches", operation_id="begin_dispatch", status_code=202)
    def begin_dispatch(
        asked: DispatchInput, background: BackgroundTasks
    ) -> DispatchInput:
        """Start a dispatch of the queue, after answering."""
        begin(
            lambda: api.start_dispatch(asked.agents, claims.model, claims.effort),
            background,
        )
        return asked

    @app.post("/evaluations", operation_id="begin_evaluation", status_code=202)
    def begin_evaluation(
        asked: EvaluationInput, background: BackgroundTasks
    ) -> EvaluationInput:
        """Start an evaluation on a labelled set of claims, after answering."""
        begin(
            lambda: api.start_evaluation(
                asked.agents, claims.model, claims.effort, asked.claim_set, asked.tiny
            ),
            background,
        )
        return asked

    return app


def serve(claims: harness.ClaimAgent) -> None:
    """Run the service until it is stopped, and leave at once if a run is going.

    Its claim agents would otherwise keep the process alive until every claim is
    worked. They save each step, so the next dispatch carries on from there.
    """
    app = create_app(claims)
    uvicorn.run(app, host=HOST, port=PORT, timeout_graceful_shutdown=STOP_SECONDS)
    if app.state.running.locked():
        os._exit(0)


if __name__ == "__main__":
    load_dotenv(override=True)
    with harness.open_claim_agent(harness.model()) as claims:
        serve(claims)
