"""Runs of the dispatcher: starting a dispatch, ending a run, and what it did."""

from collections import Counter
from collections.abc import Sequence
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import Connection, Row, RowMapping, Select, func, insert, select, update

from backend.auth import AGENT_ONLY, HANDLER_ONLY
from backend.claims import claim_summaries, to_work
from backend.configuration import current_version
from backend.db import Db, StatementDb, found, now
from backend.models import (
    Configuration,
    Dispatch,
    DispatchSummary,
    Heard,
    HeldPayout,
    Run,
    RunClaim,
    RunKind,
    RunStatus,
    Status,
    StopInput,
)
from backend.tables import claims, run_claims, runs
from backend.work import close_stopped, seconds_between, work_by_claim

agent_routes = APIRouter(dependencies=AGENT_ONLY)
handler_routes = APIRouter(dependencies=HANDLER_ONLY)


def select_run_claims() -> Select[Any]:
    """Select every run's claims, with the run's own time and cost on each."""
    worked = work_by_claim()
    return (
        claim_summaries()
        .add_columns(
            run_claims.c.run_id,
            worked.c.started_at,
            func.coalesce(worked.c.seconds, 0.0).label("seconds"),
            func.coalesce(worked.c.cost, 0.0).label("cost"),
        )
        .join(run_claims, run_claims.c.claim_id == claims.c.claim_id)
        .outerjoin(
            worked,
            (worked.c.claim_id == run_claims.c.claim_id)
            & (worked.c.run_id == run_claims.c.run_id),
        )
        .order_by(run_claims.c.run_id, run_claims.c.position)
    )


def run_facts(row: RowMapping, listed: Sequence[RunClaim]) -> dict[str, Any]:
    """Return a run's record with its time so far and the cost of its claims."""
    return {
        **row,
        "seconds": seconds_between(row["started_at"], row["finished_at"] or now()),
        "cost": sum(claim.cost for claim in listed),
        "claims": listed,
    }


def load_run(db: Connection, run_id: int) -> Run:
    """Read a run with its claims, its time and its cost, or answer 404."""
    row = found(db, select(runs).where(runs.c.run_id == run_id), f"Run {run_id}")
    mine = select_run_claims().where(run_claims.c.run_id == run_id)
    listed = [RunClaim.model_validate(dict(r)) for r in db.execute(mine).mappings()]
    return Run.model_validate(run_facts(row, listed))


def create_run(
    db: Connection, kind: RunKind, agents: int, version: Configuration, **more: Any
) -> int:
    """Record a new run of a version, in the caller's transaction; return its id."""
    started_at = now()
    values = {
        "kind": kind,
        "status": "running",
        "started_at": started_at,
        "heard_at": started_at,
        "agents": agents,
        "version": version.version,
        "model": version.model,
        "effort": version.effort,
    }
    added = insert(runs).values(values | more).returning(runs.c.run_id)
    return db.execute(added).scalar_one()


def add_run_claims(db: Connection, run_id: int, listed: list[dict[str, Any]]) -> None:
    """Record the claims a run works, in order, each a copy or not."""
    rows = [
        {"run_id": run_id, "position": position, **claim}
        for position, claim in enumerate(listed, start=1)
    ]
    if rows:
        db.execute(insert(run_claims), rows)


def create_dispatch(db: Connection, agents: int) -> int:
    """Record a dispatch of the current version on each claim still to be worked.

    It is for the caller's transaction. Return its run's id.
    """
    listing = (
        select(claims.c.claim_id)
        .where(to_work())
        .order_by(claims.c.submitted_on, claims.c.claim_id)
    )
    listed = [dict(row) for row in db.execute(listing).mappings()]
    run_id = create_run(db, "dispatch", agents, current_version(db))
    add_run_claims(db, run_id, listed)
    return run_id


def end_run(
    db: Connection,
    run_id: int,
    status: RunStatus,
    finished_at: str,
    why_stopped: str | None = None,
) -> None:
    """Record how and when a run ended, in the caller's transaction."""
    ended = {
        "status": status,
        "finished_at": finished_at,
        "why_stopped": why_stopped,
    }
    db.execute(update(runs).where(runs.c.run_id == run_id).values(ended))


def lock_run(db: Connection, run_id: int) -> Run:
    """Read a run to change it, holding others off."""
    # As in claims.py, an update that changes nothing holds it on either database.
    mine = update(runs).where(runs.c.run_id == run_id)
    db.execute(mine.values(heard_at=runs.c.heard_at))
    return load_run(db, run_id)


def lock_running(db: Connection, run_id: int) -> Run:
    """Lock a run that is still going, or refuse to change it."""
    run = lock_run(db, run_id)
    if run.status != "running":
        raise HTTPException(409, f"Run {run_id} is {run.status}")
    return run


def stop_run(db: Connection, run: Run, why: str) -> None:
    """Stop a run that broke off, as of when its agents' last work ended."""
    ended_at = close_stopped(db, run.run_id) or run.started_at
    end_run(db, run.run_id, "stopped", ended_at, why)


def stop_if_running(db: Connection, run_id: int, why: str) -> None:
    """Stop a run, unless it has ended meanwhile."""
    run = lock_run(db, run_id)
    if run.status == "running":
        stop_run(db, run, why)


def runs_going(db: Connection) -> Sequence[Row[Any, Any, Any]]:
    """List the dispatches and evaluations that are running outside a round."""
    going = select(runs.c.run_id, runs.c.kind, runs.c.heard_at).where(
        runs.c.status == "running", runs.c.round_id.is_(None)
    )
    return db.execute(going).all()


def summarize(listed: list[RunClaim]) -> DispatchSummary:
    """Say how a dispatch's claims stand now, from their records."""
    decided = Counter(claim.decision for claim in listed)
    ids: dict[Status, list[str]] = {}
    for claim in listed:
        ids.setdefault(claim.status, []).append(claim.claim_id)
    return DispatchSummary(
        approved=decided["approve"],
        declined=decided["decline"],
        referred=decided["refer"],
        waiting_for_sign_off=[
            HeldPayout(claim_id=claim.claim_id, payout=claim.payout or 0)
            for claim in listed
            if claim.status == "waiting_for_sign_off"
        ],
        sent_back=ids.get("sent_back", []),
        left_for_handler=ids.get("left_for_handler", []),
        in_progress=ids.get("in_progress", []),
        waiting=ids.get("waiting", []),
    )


@handler_routes.get("/dispatches/current", operation_id="get_current_dispatch")
def get_current_dispatch(db: StatementDb) -> Dispatch | None:
    """Read the latest dispatch with its claims, and its summary once it has ended."""
    dispatches = select(func.max(runs.c.run_id)).where(runs.c.kind == "dispatch")
    latest = db.execute(dispatches).scalar()
    if latest is None:
        return None
    run = load_run(db, latest)
    summary = None if run.status == "running" else summarize(run.claims)
    return Dispatch(**run.model_dump(), summary=summary)


@agent_routes.get("/runs/{run_id}", operation_id="get_run")
def get_run(run_id: int, db: StatementDb) -> Run:
    """Read a run with its claims, its time and its cost."""
    return load_run(db, run_id)


@agent_routes.post("/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int, db: Db) -> Run:
    """Record that a dispatch worked all its claims and finished."""
    with db.begin():
        if lock_running(db, run_id).kind != "dispatch":
            raise HTTPException(409, f"Run {run_id} is an evaluation, so it is graded")
        end_run(db, run_id, "finished", now())
        return load_run(db, run_id)


@agent_routes.post("/runs/{run_id}/heard", operation_id="keep_run")
def keep_run(run_id: int, db: StatementDb) -> Heard:
    """Note that the agent is still working on a run."""
    word = Heard(heard_at=now())
    going = (runs.c.run_id == run_id) & (runs.c.status == "running")
    db.execute(update(runs).where(going).values(word.model_dump()))
    return word


@agent_routes.post("/runs/{run_id}/failure", operation_id="fail_run")
def fail_run(run_id: int, stop: StopInput, db: Db) -> Run:
    """Stop a run whose work broke off, and no other."""
    with db.begin():
        stop_run(db, lock_running(db, run_id), stop.why)
        return load_run(db, run_id)
