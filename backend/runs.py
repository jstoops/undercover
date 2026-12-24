"""Runs of the queue agent, each with its to-do list and summary."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import Connection, delete, func, insert, select, update

from backend.claims import load_claim, record_failure
from backend.db import Db, found, now
from backend.models import FinishInput, Run, RunInput, TodosInput
from backend.tables import claims, runs, todos

router = APIRouter()


def load_run(db: Connection, run_id: int) -> Run:
    """Read a run with its to-do list, or answer 404."""
    row = found(db, select(runs).where(runs.c.run_id == run_id), f"Run {run_id}")
    items = select(todos).where(todos.c.run_id == run_id).order_by(todos.c.position)
    listed = [dict(item) for item in db.execute(items).mappings()]
    return Run.model_validate({**row, "todos": listed})


def running(db: Connection, run_id: int) -> Run:
    """Read a run, or answer 409 unless it is still running."""
    run = load_run(db, run_id)
    if run.status != "running":
        raise HTTPException(409, f"Run {run_id} is {run.status}")
    return run


@router.post("/runs", operation_id="start_run")
def start_run(run: RunInput, db: Db) -> Run:
    """Start a run of the queue, stopping any earlier run that never finished."""
    stopped = {
        "status": "stopped",
        "finished_at": now(),
        "summary": "The run stopped before it finished.",
    }
    with db.begin():
        earlier = update(runs).where(runs.c.status == "running").values(stopped)
        if db.execute(earlier).rowcount:
            stuck = select(claims.c.claim_id).where(claims.c.status == "in_progress")
            for claim_id in db.execute(stuck).scalars().all():
                record_failure(
                    db,
                    load_claim(db, claim_id),
                    "",
                    "The run stopped before this claim was decided",
                )
        values = {"cap": run.cap, "status": "running", "started_at": now()}
        added = db.execute(insert(runs).values(values).returning(runs.c.run_id))
        return load_run(db, added.scalar_one())


@router.get("/runs/current", operation_id="get_current_run")
def get_current_run(db: Db) -> Run | None:
    """Read the latest run with its to-do list, or nothing before the first run."""
    latest = db.execute(select(func.max(runs.c.run_id))).scalar()
    return load_run(db, latest) if latest else None


@router.put("/runs/{run_id}/todos", operation_id="save_todos")
def save_todos(run_id: int, saved: TodosInput, db: Db) -> Run:
    """Save the queue agent's to-do list for a run as it now stands."""
    rows = [
        {"run_id": run_id, "position": position, **todo.model_dump()}
        for position, todo in enumerate(saved.todos, start=1)
    ]
    with db.begin():
        running(db, run_id)
        db.execute(delete(todos).where(todos.c.run_id == run_id))
        if rows:
            db.execute(insert(todos), rows)
        return load_run(db, run_id)


@router.post("/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int, finish: FinishInput, db: Db) -> Run:
    """Record how a run ended, finished or stopped, and its summary."""
    values = {
        "status": finish.outcome,
        "finished_at": now(),
        "summary": finish.summary,
    }
    with db.begin():
        running(db, run_id)
        db.execute(update(runs).where(runs.c.run_id == run_id).values(values))
        return load_run(db, run_id)
