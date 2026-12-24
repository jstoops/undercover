"""The agent's work on the claims: the time it spends and its model calls."""

from datetime import datetime

from fastapi import APIRouter
from sqlalchemy import Connection, insert, select, update

from backend.claims import insert_steps, load_claim
from backend.db import Db, found, now
from backend.models import ModelCallInput, Work, WorkInput
from backend.tables import model_calls, work

router = APIRouter()


def load_work(db: Connection, work_id: int) -> Work:
    """Read a stretch of work, or answer 404."""
    stretch = select(work).where(work.c.work_id == work_id)
    return Work.model_validate(dict(found(db, stretch, f"Work {work_id}")))


def close(db: Connection, stretch: Work, finished_at: str) -> None:
    """Record when a stretch of work ended and how long it took."""
    took = datetime.fromisoformat(finished_at) - datetime.fromisoformat(
        stretch.started_at
    )
    closed = update(work).where(work.c.work_id == stretch.work_id)
    times = {"finished_at": finished_at, "seconds": took.total_seconds()}
    db.execute(closed.values(times))


@router.post("/claims/{claim_id}/work", operation_id="start_work")
def start_work(claim_id: str, started: WorkInput, db: Db) -> Work:
    """Record that the agent starts a stretch of work on a claim, in a run or none."""
    with db.begin():
        load_claim(db, claim_id)
        values = {"claim_id": claim_id, "started_at": now(), **started.model_dump()}
        added = db.execute(insert(work).values(values).returning(work.c.work_id))
        return load_work(db, added.scalar_one())


@router.post("/work/{work_id}/finish", operation_id="finish_work")
def finish_work(work_id: int, db: Db) -> Work:
    """Record that a stretch of work ended; repeating it changes nothing."""
    with db.begin():
        stretch = load_work(db, work_id)
        if stretch.finished_at is None:
            close(db, stretch, now())
        return load_work(db, work_id)


@router.post("/work/{work_id}/model-calls", operation_id="add_model_call")
def add_model_call(work_id: int, call: ModelCallInput, db: Db) -> Work:
    """Record a model call's tokens and cost, with the steps its reply asked for."""
    with db.begin():
        stretch = load_work(db, work_id)
        used = call.model_dump(exclude={"steps"})
        db.execute(insert(model_calls).values(work_id=work_id, **used))
        if call.steps:
            insert_steps(db, stretch.claim_id, call.steps)
        return stretch
