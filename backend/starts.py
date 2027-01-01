"""A handler's requests that start the agent's work, which goes one piece at a time.

Each first checks and records what it starts, in one short transaction, and lets go of
its connection. Only then does it ask the agent, and if the agent didn't take the work,
it takes back what it recorded.
"""

from collections.abc import Callable

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import Connection, update

from backend import agent_service
from backend.auth import HANDLER_ONLY, Senior
from backend.configuration import current_version
from backend.db import on_own_connection
from backend.evaluations import add_evaluation
from backend.heartbeat import is_heard
from backend.models import (
    AgentsInput,
    ApprovalInput,
    EvaluationRequest,
    Handler,
    RejectionInput,
)
from backend.rounds import (
    Review,
    clear_review,
    open_round,
    record_review,
    rounds_going,
    stop_if_open,
)
from backend.runs import create_dispatch, runs_going, stop_if_running
from backend.tables import turns

WENT_QUIET = "The agent stopped answering"

Undo = Callable[[Connection, str], None]

handler_routes = APIRouter(dependencies=HANDLER_ONLY)


def take_turn(db: Connection) -> None:
    """Refuse a start while something is going, and hold off any other until we commit.

    Work the agent has gone quiet on is stopped first, and doesn't count as going.
    """
    # As in claims.py, an update that changes nothing holds the row on either database.
    db.execute(update(turns).values(turn_id=turns.c.turn_id))
    for run in runs_going(db):
        require_quiet(run.heard_at, f"{run.kind.capitalize()} {run.run_id}")
        stop_if_running(db, run.run_id, WENT_QUIET)
    for row in rounds_going(db):
        require_quiet(row["heard_at"], f"Round {row['round_id']}")
        stop_if_open(db, row["round_id"], WENT_QUIET)


def require_quiet(heard_at: str, name: str) -> None:
    """Refuse a start while the agent is still heard from on some other work."""
    if is_heard(heard_at):
        raise HTTPException(409, f"{name} is running. Try again once it ends")


def take_back(db: Connection, undo: Undo, why: str) -> None:
    """Undo what a start recorded, in a transaction of its own."""
    with db.begin():
        undo(db, why)


async def ask(undo: Undo, operation: str, **inputs: int) -> None:
    """Ask the agent to do recorded work, and undo the record if it didn't take it.

    When no answer comes back the work may have started, so the record stays.
    """
    try:
        await run_in_threadpool(agent_service.ask, operation, **inputs)
    except agent_service.NotTaken as error:
        await on_own_connection(take_back, undo, error.detail)
        raise


def begin_dispatch(db: Connection, asked: AgentsInput) -> int:
    """Take a turn and record a dispatch of the queue; return its run's id."""
    with db.begin():
        take_turn(db)
        return create_dispatch(db, asked.agents)


def begin_evaluation(db: Connection, asked: EvaluationRequest) -> int:
    """Take a turn and record an evaluation of the current version."""
    with db.begin():
        take_turn(db)
        return add_evaluation(db, asked, current_version(db), None)


def begin_round(db: Connection, handler: Handler) -> int:
    """Take a turn and open a round for a handler; return its id."""
    with db.begin():
        take_turn(db)
        return open_round(db, handler)


def begin_review(
    db: Connection,
    round_id: int,
    proposal_id: int,
    handler: Handler,
    reason: str | None,
) -> Review:
    """Take a turn and record a handler's review; only a rejection has a reason."""
    with db.begin():
        take_turn(db)
        return record_review(db, round_id, proposal_id, handler, reason)


@handler_routes.post(
    "/agent/dispatches", operation_id="request_dispatch", status_code=202
)
async def request_dispatch(asked: AgentsInput) -> AgentsInput:
    """Start a dispatch of the queue with this many claim agents."""
    run_id = await on_own_connection(begin_dispatch, asked)
    await ask(
        lambda db, why: stop_if_running(db, run_id, why), "work_run", run_id=run_id
    )
    return asked


@handler_routes.post(
    "/agent/evaluations", operation_id="request_evaluation", status_code=202
)
async def request_evaluation(asked: EvaluationRequest) -> EvaluationRequest:
    """Start an evaluation of the current version on a labelled set of claims."""
    run_id = await on_own_connection(begin_evaluation, asked)
    await ask(
        lambda db, why: stop_if_running(db, run_id, why), "work_run", run_id=run_id
    )
    return asked


@handler_routes.post("/agent/rounds", operation_id="request_round", status_code=202)
async def request_round(handler: Senior) -> Handler:
    """Start a round of the improver for the signed-in handler."""
    round_id = await on_own_connection(begin_round, handler)
    await ask(
        lambda db, why: stop_if_open(db, round_id, why), "work_round", round_id=round_id
    )
    return handler


async def review(
    round_id: int, proposal_id: int, handler: Handler, reason: str | None
) -> None:
    """Record a handler's review, and have the agent carry the round on from it."""
    given = (round_id, proposal_id, handler, reason)
    made = await on_own_connection(begin_review, *given)
    await ask(
        lambda db, _: clear_review(db, made),
        "carry_round_on",
        round_id=round_id,
        proposal_id=proposal_id,
    )


@handler_routes.post(
    "/agent/rounds/{round_id}/approval",
    operation_id="request_approval",
    status_code=202,
)
async def request_approval(
    round_id: int, asked: ApprovalInput, handler: Senior
) -> ApprovalInput:
    """Approve a proposal as the signed-in handler, and carry its round on."""
    await review(round_id, asked.proposal_id, handler, None)
    return asked


@handler_routes.post(
    "/agent/rounds/{round_id}/rejection",
    operation_id="request_rejection",
    status_code=202,
)
async def request_rejection(
    round_id: int, asked: RejectionInput, handler: Senior
) -> RejectionInput:
    """Reject a proposal as the signed-in handler, and carry its round on."""
    await review(round_id, asked.proposal_id, handler, asked.reason)
    return asked
