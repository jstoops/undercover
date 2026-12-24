"""Runs of the dispatcher: starting one, ending it, and what it did and cost."""

from collections import Counter

from fastapi import APIRouter, HTTPException
from sqlalchemy import Connection, func, insert, select, update

from backend import agent_service
from backend.claims import claim_summaries
from backend.db import Db, StatementDb, found, now
from backend.models import (
    AgentsInput,
    Dispatch,
    DispatchSummary,
    HeldPayout,
    Run,
    RunClaim,
    RunInput,
    RunKind,
    RunStatus,
    Status,
)
from backend.tables import claims, run_claims, runs
from backend.work import close_stopped, seconds_between, work_by_claim

router = APIRouter()


def list_run_claims(db: Connection, run_id: int) -> list[RunClaim]:
    """List a run's claims in order, with the run's own time and cost on each."""
    worked = work_by_claim()
    listed = (
        claim_summaries()
        .add_columns(
            worked.c.started_at,
            func.coalesce(worked.c.seconds, 0.0).label("seconds"),
            func.coalesce(worked.c.cost, 0.0).label("cost"),
        )
        .join(run_claims, run_claims.c.claim_id == claims.c.claim_id)
        .outerjoin(
            worked,
            (worked.c.claim_id == claims.c.claim_id) & (worked.c.run_id == run_id),
        )
        .where(run_claims.c.run_id == run_id)
        .order_by(run_claims.c.position)
    )
    return [RunClaim.model_validate(dict(row)) for row in db.execute(listed).mappings()]


def load_run(db: Connection, run_id: int) -> Run:
    """Read a run with its claims, its time and its cost, or answer 404."""
    row = found(db, select(runs).where(runs.c.run_id == run_id), f"Run {run_id}")
    listed = list_run_claims(db, run_id)
    return Run.model_validate(
        {
            **row,
            "seconds": seconds_between(row["started_at"], row["finished_at"] or now()),
            "cost": sum(claim.cost for claim in listed),
            "claims": listed,
        }
    )


def create_run(
    db: Connection, kind: RunKind, run: RunInput, claim_ids: list[str]
) -> int:
    """Record a new run and the claims it works, in the caller's transaction."""
    values = {"kind": kind, "status": "running", "started_at": now()}
    added = insert(runs).values(values | run.model_dump()).returning(runs.c.run_id)
    run_id = db.execute(added).scalar_one()
    rows = [
        {"run_id": run_id, "position": position, "claim_id": claim_id}
        for position, claim_id in enumerate(claim_ids, start=1)
    ]
    if rows:
        db.execute(insert(run_claims), rows)
    return run_id


def end_run(db: Connection, run_id: int, status: RunStatus, finished_at: str) -> None:
    """Record how and when a run ended, in the caller's transaction."""
    ended = {"status": status, "finished_at": finished_at}
    db.execute(update(runs).where(runs.c.run_id == run_id).values(ended))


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
        awaiting_sign_off=[
            HeldPayout(claim_id=claim.claim_id, payout=claim.payout or 0)
            for claim in listed
            if claim.status == "awaiting_sign_off"
        ],
        left_for_handler=ids.get("left_for_handler", []),
        in_progress=ids.get("in_progress", []),
        waiting=ids.get("waiting", []),
    )


@router.post("/agent/dispatches", operation_id="request_dispatch", status_code=202)
def request_dispatch(asked: AgentsInput) -> AgentsInput:
    """Ask the agent's service to start a dispatch with this many claim agents."""
    agent_service.start_dispatch(asked.agents)
    return asked


@router.post("/dispatches", operation_id="start_dispatch")
def start_dispatch(run: RunInput, db: Db) -> Run:
    """Start a dispatch on each claim in progress or waiting, oldest submitted first."""
    to_work = (
        select(claims.c.claim_id)
        .where(claims.c.status.in_(["in_progress", "waiting"]))
        .order_by(claims.c.submitted_on, claims.c.claim_id)
    )
    with db.begin():
        claim_ids = list(db.execute(to_work).scalars())
        return load_run(db, create_run(db, "dispatch", run, claim_ids))


@router.get("/dispatches/current", operation_id="get_current_dispatch")
def get_current_dispatch(db: StatementDb) -> Dispatch | None:
    """Read the latest dispatch with its claims, and its summary once it has ended."""
    dispatches = select(func.max(runs.c.run_id)).where(runs.c.kind == "dispatch")
    latest = db.execute(dispatches).scalar()
    if latest is None:
        return None
    run = load_run(db, latest)
    summary = None if run.status == "running" else summarize(run.claims)
    return Dispatch(**run.model_dump(), summary=summary)


@router.get("/runs/{run_id}", operation_id="get_run")
def get_run(run_id: int, db: StatementDb) -> Run:
    """Read a run with its claims, its time and its cost."""
    return load_run(db, run_id)


@router.post("/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int, db: Db) -> Run:
    """Record that a run worked all its claims and finished."""
    with db.begin():
        run = load_run(db, run_id)
        if run.status != "running":
            raise HTTPException(409, f"Run {run_id} is {run.status}")
        end_run(db, run_id, "finished", now())
        return load_run(db, run_id)


@router.post("/runs/stop", operation_id="stop_runs")
def stop_runs(db: Db) -> list[int]:
    """Mark any run still running as stopped, when its agents' last work ended."""
    with db.begin():
        left = select(runs.c.run_id, runs.c.started_at).where(
            runs.c.status == "running"
        )
        stopped = db.execute(left).all()
        for run_id, started_at in stopped:
            end_run(db, run_id, "stopped", close_stopped(db, run_id) or started_at)
        return [run_id for run_id, _ in stopped]
