"""The agent's web service: dispatches, evaluations and the improver's rounds.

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

from agent import api, background, dispatcher, harness, improver_api
from agent.improver import Improver

HOST, PORT = "127.0.0.1", 8002
STOP_SECONDS = 1
RESTARTED = "The agent's service was restarted"


class DispatchInput(BaseModel):
    """How many claim agents to work at once."""

    agents: int


class EvaluationInput(DispatchInput):
    """Which labelled claims to work, and whether to work just the tiny ones."""

    claim_set: str
    tiny: bool


class RoundInput(BaseModel):
    """The handler who starts a round."""

    handler_id: str


class ApprovalInput(RoundInput):
    """The proposal a handler approves."""

    proposal_id: int


class RejectionInput(ApprovalInput):
    """The proposal a handler rejects, and why."""

    reason: str


def stop_everything(why: str) -> None:
    """Mark a run and a round that broke off as stopped."""
    api.stop_runs(why)
    improver_api.stop_rounds(why)


class Desk:
    """Does one thing at a time, and says what it is to anything refused."""

    def __init__(self, claims: harness.ClaimAgent) -> None:
        self.claims = claims
        self.improver = Improver(claims)
        self.running = Lock()
        self.name = "Something else"

    def take(self, name: str) -> None:
        """Start something, or refuse because something is running."""
        if not self.running.acquire(blocking=False):
            raise HTTPException(409, f"{self.name} is running. Try again once it ends")
        self.name = name

    def record[T](self, note: Callable[[], T]) -> T:
        """Record what a handler asked before working on it, or pass on a refusal."""
        try:
            return note()
        except Exception as error:
            self.running.release()
            if isinstance(error, api.Refused):
                raise HTTPException(409, error.detail) from error
            raise

    def work(self, job: Callable[[], None]) -> None:
        """Do a job to its end; what breaks off is marked stopped, with the reason."""
        try:
            job()
        except api.Refused as refused:  # A handler stopped the round meanwhile.
            print(f"{refused.detail}, so its work ends", flush=True)
            stop_everything(str(refused.detail))
        except (harness.OutOfCredit, harness.ReplyTooLong) as known:
            print(known, flush=True)
            stop_everything(str(known))
        except Exception as error:
            stop_everything(f"The work broke off: {type(error).__name__}")
            raise
        finally:
            self.running.release()

    def dispatch(self, asked: DispatchInput) -> None:
        """Work the queue."""
        dispatcher.work_run(api.start_dispatch(asked.agents), self.claims)

    def evaluate(self, asked: EvaluationInput) -> None:
        """Work an evaluation of the current version."""
        run = api.start_evaluation(asked.agents, asked.claim_set, asked.tiny)
        dispatcher.work_run(run, self.claims)

    def answer(
        self,
        round_id: int,
        given: ApprovalInput,
        rejected: str | None,
        tasks: BackgroundTasks,
    ) -> None:
        """Record a handler's answer to a proposal, and work the round on from it."""
        self.take("The improver")
        approved = rejected is None
        decision = {**given.model_dump(), "approved": approved, "reason": rejected}
        self.record(lambda: improver_api.decide_proposal(round_id, decision))
        tasks.add_task(
            self.work, lambda: self.improver.carry_on(round_id, approved, rejected)
        )


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Stop what an earlier service left running; a round may go on waiting."""
    stop_everything(RESTARTED)
    yield


def create_app(claims: harness.ClaimAgent) -> FastAPI:
    """Build the service around the claim agent it runs."""
    app = FastAPI(title="The UnderCover Agent", lifespan=lifespan)
    desk = app.state.desk = Desk(claims)

    @app.post("/dispatches", operation_id="begin_dispatch", status_code=202)
    def begin_dispatch(asked: DispatchInput, tasks: BackgroundTasks) -> DispatchInput:
        """Start a dispatch of the queue, after answering."""
        desk.take("A dispatch")
        tasks.add_task(desk.work, lambda: desk.dispatch(asked))
        return asked

    @app.post("/evaluations", operation_id="begin_evaluation", status_code=202)
    def begin_evaluation(
        asked: EvaluationInput, tasks: BackgroundTasks
    ) -> EvaluationInput:
        """Start an evaluation on a labelled set of claims, after answering."""
        desk.take("An evaluation")
        tasks.add_task(desk.work, lambda: desk.evaluate(asked))
        return asked

    @app.post("/rounds", operation_id="begin_round", status_code=202)
    def begin_round(asked: RoundInput, tasks: BackgroundTasks) -> dict[str, int]:
        """Start a round for a handler, and work it after answering."""
        desk.take("The improver")
        round_id = desk.record(lambda: improver_api.start_round(asked.handler_id))
        tasks.add_task(desk.work, lambda: desk.improver.begin(round_id))
        return {"round_id": round_id}

    @app.post("/rounds/{round_id}/approval", operation_id="approve", status_code=202)
    def approve(
        round_id: int, given: ApprovalInput, tasks: BackgroundTasks
    ) -> ApprovalInput:
        """Record a handler's approval, and work the round on after answering."""
        desk.answer(round_id, given, None, tasks)
        return given

    @app.post("/rounds/{round_id}/rejection", operation_id="reject", status_code=202)
    def reject(
        round_id: int, given: RejectionInput, tasks: BackgroundTasks
    ) -> RejectionInput:
        """Record a handler's rejection, and work the round on after answering."""
        desk.answer(round_id, given, given.reason, tasks)
        return given

    def resume(claim: api.Json) -> None:
        """Work a claim that was answered, telling the app that it is still going."""
        with background.telling(lambda: api.keep_claim(claim["claim_id"])):
            claims.work(claim, None)

    @app.post("/claims/{claim_id}/resume", operation_id="resume_claim", status_code=202)
    def resume_claim(claim_id: str, tasks: BackgroundTasks) -> dict[str, str]:
        """Carry on a claim that a handler has answered, beside anything else."""
        try:
            claim = claims.take_answer(claim_id)
        except api.Refused as refused:
            raise HTTPException(409, refused.detail) from refused
        tasks.add_task(resume, claim)
        return {"claim_id": claim_id}

    return app


def serve(claims: harness.ClaimAgent) -> None:
    """Run the service until it is stopped, and leave at once if work is going.

    Its claim agents would otherwise keep the process alive until every claim is
    worked. They save each step, so the next dispatch carries on from there.
    """
    app = create_app(claims)
    uvicorn.run(app, host=HOST, port=PORT, timeout_graceful_shutdown=STOP_SECONDS)
    if app.state.desk.running.locked():
        os._exit(0)


if __name__ == "__main__":
    load_dotenv(override=True)
    with harness.open_claim_agent() as claims:
        serve(claims)
