"""The agent's work on the claims: the time it spends and its model calls."""

from datetime import datetime

from fastapi import APIRouter
from sqlalchemy import Connection, Subquery, func, insert, select, update

from backend.auth import AGENT_ONLY
from backend.claims import insert_steps, load_claim
from backend.db import Db, StatementDb, found, now
from backend.models import ModelCallInput, Work, WorkInput
from backend.tables import model_calls, steps, work

agent_routes = APIRouter(dependencies=AGENT_ONLY)


def load_work(db: Connection, work_id: int) -> Work:
    """Read a stretch of work, or answer 404."""
    stretch = select(work).where(work.c.work_id == work_id)
    return Work.model_validate(dict(found(db, stretch, f"Work {work_id}")))


def seconds_between(started_at: str, finished_at: str) -> float:
    """Return the seconds from one recorded time to another."""
    took = datetime.fromisoformat(finished_at) - datetime.fromisoformat(started_at)
    return took.total_seconds()


def close(db: Connection, stretch: Work, finished_at: str) -> Work:
    """Record when a stretch of work ended and how long it took."""
    seconds = seconds_between(stretch.started_at, finished_at)
    times = {"finished_at": finished_at, "seconds": seconds}
    db.execute(update(work).where(work.c.work_id == stretch.work_id).values(times))
    return stretch.model_copy(update=times)


def close_stopped(db: Connection, run_id: int) -> str | None:
    """End what a stopped run left open at its last step; return when it all ended."""
    left_open = select(work).where(work.c.run_id == run_id, work.c.seconds.is_(None))
    for row in db.execute(left_open).mappings().all():
        stretch = Work.model_validate(dict(row))
        last_step = select(func.max(steps.c.created_at)).where(
            steps.c.claim_id == stretch.claim_id,
            steps.c.created_at >= stretch.started_at,
        )
        close(db, stretch, db.execute(last_step).scalar() or stretch.started_at)
    ended = select(func.max(work.c.finished_at)).where(work.c.run_id == run_id)
    return db.execute(ended).scalar()


def work_by_claim() -> Subquery:
    """Add up each run's own work on each claim: when it started, time and cost."""
    costs = (
        select(model_calls.c.work_id, func.sum(model_calls.c.cost).label("cost"))
        .group_by(model_calls.c.work_id)
        .subquery()
    )
    return (
        select(
            work.c.run_id,
            work.c.claim_id,
            func.min(work.c.started_at).label("started_at"),
            func.coalesce(func.sum(work.c.seconds), 0.0).label("seconds"),
            func.coalesce(func.sum(costs.c.cost), 0.0).label("cost"),
        )
        .outerjoin(costs, work.c.work_id == costs.c.work_id)
        .group_by(work.c.run_id, work.c.claim_id)
        .subquery()
    )


@agent_routes.post("/claims/{claim_id}/work", operation_id="start_work")
def start_work(claim_id: str, started: WorkInput, db: StatementDb) -> Work:
    """Record that the agent starts a stretch of work on a claim, in a run or none."""
    load_claim(db, claim_id)
    values = {"claim_id": claim_id, "started_at": now(), **started.model_dump()}
    added = db.execute(insert(work).values(values).returning(work))
    return Work.model_validate(dict(added.mappings().one()))


@agent_routes.post("/work/{work_id}/finish", operation_id="finish_work")
def finish_work(work_id: int, db: StatementDb) -> Work:
    """Record that a stretch of work ended; repeating it changes nothing."""
    stretch = load_work(db, work_id)
    return stretch if stretch.finished_at else close(db, stretch, now())


@agent_routes.post("/work/{work_id}/model-calls", operation_id="add_model_call")
def add_model_call(work_id: int, call: ModelCallInput, db: Db) -> Work:
    """Record a model call's tokens and cost, with the steps its reply asked for."""
    with db.begin():
        stretch = load_work(db, work_id)
        used = call.model_dump(exclude={"steps"})
        db.execute(insert(model_calls).values(work_id=work_id, **used))
        if call.steps:
            insert_steps(db, stretch.claim_id, call.steps)
        return stretch
