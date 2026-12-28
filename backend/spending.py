"""What a round has spent, what is left of its limit, and whether it may go on."""

from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import Connection, func, select

from backend.db import one
from backend.models import AllowedModel, ModelChoice, RoundCost
from backend.tables import (
    grades,
    improver_calls,
    model_calls,
    rounds,
    run_claims,
    runs,
    work,
)


def round_costs(db: Connection) -> defaultdict[int, RoundCost]:
    """Add up what each round has cost: the improver, its evaluations and the judge."""
    parts = {
        "improver": select(
            improver_calls.c.round_id, func.sum(improver_calls.c.cost)
        ).group_by(improver_calls.c.round_id),
        "evaluations": select(runs.c.round_id, func.sum(model_calls.c.cost))
        .join(work, work.c.run_id == runs.c.run_id)
        .join(model_calls, model_calls.c.work_id == work.c.work_id)
        .group_by(runs.c.round_id),
        "judge": select(runs.c.round_id, func.sum(grades.c.cost))
        .join(run_claims, run_claims.c.run_id == runs.c.run_id)
        .join(grades, grades.c.claim_id == run_claims.c.claim_id)
        .group_by(runs.c.round_id),
    }
    costs = defaultdict(lambda: RoundCost(improver=0, evaluations=0, judge=0))
    for part, query in parts.items():
        for round_id, cost in db.execute(query):
            if round_id is not None:
                setattr(costs[round_id], part, cost)
    return costs


def left(db: Connection, round_id: int, limit: float) -> float:
    """Return what a round may still spend, or 0 once it has spent its limit."""
    return max(limit - round_costs(db)[round_id].total, 0)


def why_ended(db: Connection, round_id: int) -> str | None:
    """Say why a round may start no more claims or model calls, or None if it may."""
    row = one(db, select(rounds).where(rounds.c.round_id == round_id))
    if row is None or row["status"] != "open":
        return f"Round {round_id} is over"
    limit = row["settings"]["round_limit"]
    if left(db, round_id, limit) == 0:
        return f"Round {round_id} has spent its limit of ${limit:,.2f}"
    return None


def why_no_claim(db: Connection, run_id: int) -> str | None:
    """Say why an evaluation may start no more claims, or None if it may."""
    round_id = db.execute(select(runs.c.round_id).where(runs.c.run_id == run_id))
    in_round = round_id.scalar()
    return None if in_round is None else why_ended(db, in_round)


def highest_cost(db: Connection, model: str) -> float | None:
    """Return the most a model's claims have cost on average in one run."""
    average = func.sum(model_calls.c.cost) / func.count(work.c.claim_id.distinct())
    by_run = (
        select(average.label("cost"))
        .join(work, model_calls.c.work_id == work.c.work_id)
        .join(runs, runs.c.run_id == work.c.run_id)
        .where(runs.c.model == model)
        .group_by(runs.c.run_id)
        .subquery()
    )
    return db.execute(select(func.max(by_run.c.cost))).scalar()


def estimate(
    db: Connection,
    claims: int,
    wanted: ModelChoice,
    current: ModelChoice,
    allowed: Sequence[AllowedModel],
) -> float:
    """Estimate what a model costs on some claims, before they start.

    A model with no runs yet is judged by the current one's, and their prices. With
    nothing to go by the estimate is 0, and the limit still holds as claims start.
    """
    seen = highest_cost(db, wanted.model)
    if seen is not None:
        return claims * seen
    prices = {model.model: model for model in allowed}
    new, old = prices.get(wanted.model), prices.get(current.model)
    if not new or not old or not old.price_in or not old.price_out:
        return 0
    dearer = max(new.price_in / old.price_in, new.price_out / old.price_out)
    return claims * (highest_cost(db, current.model) or 0) * dearer
