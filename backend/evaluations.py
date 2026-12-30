"""Evaluations of the agent: working copies of claims we have answers for, scored.

This is the only module that reads the handlers' decisions, the answer key.
"""

from collections import defaultdict
from itertools import groupby
from typing import Any

from fastapi import APIRouter
from sqlalchemy import (
    ColumnElement,
    Connection,
    RowMapping,
    Select,
    Table,
    func,
    insert,
    select,
)

from backend import agent_service, judge
from backend.auth import AGENT_ONLY, HANDLER_ONLY
from backend.claims import add_copies
from backend.configuration import current_version
from backend.db import Db, StatementDb, found, now
from backend.judge import AgentsAnswer, HandlersAnswer
from backend.models import (
    AgentsSide,
    ClaimSet,
    EvaluatedClaim,
    Evaluation,
    EvaluationDetails,
    EvaluationRequest,
    HandlersSide,
    ReviewedClaim,
    ReviewedClaims,
    Run,
    Scores,
    SetScores,
    Version,
    VersionScores,
)
from backend.runs import (
    add_run_claims,
    create_run,
    end_run,
    load_run,
    require_running,
    run_facts,
    select_run_claims,
)
from backend.scoring import (
    UNDECIDED,
    Answer,
    average,
    average_scores,
    is_right,
    mistake_cost,
    run_scores,
)
from backend.settings import only_model
from backend.spending import why_no_claim
from backend.tables import (
    claims,
    decisions,
    grades,
    handler_decisions,
    held_out_claims,
    run_claims,
    runs,
)

SOURCES: dict[ClaimSet, Table] = {"evaluation": claims, "held_out": held_out_claims}
FIRST_COPY = 100_000
RUN_SPACING = 100
WEAKEST = 5

EVALUATIONS = select(runs).where(runs.c.kind == "evaluation")

agent_routes = APIRouter(dependencies=AGENT_ONLY)
handler_routes = APIRouter(dependencies=HANDLER_ONLY)


def copy_id(run_id: int, position: int) -> str:
    """Make a copy's id, which looks like any other claim's to the agent."""
    return f"CLM-{FIRST_COPY + run_id * RUN_SPACING + position}"


def answers(claim: EvaluatedClaim) -> tuple[Answer, Answer]:
    """Pair the agent's answer with the handler's; none counts as a referral."""
    decided = claim.decision and Answer(claim.decision, claim.payout or 0)
    expected = Answer(claim.handler_decision, claim.handler_payout)
    return decided or UNDECIDED, expected


def evaluated(row: RowMapping) -> EvaluatedClaim:
    """Read one claim of an evaluation, and mark the agent's answer."""
    grade = None
    if row["letter"]:
        grade = {column.name: row[column] for column in grades.c}
    unmarked = {"right": False, "mistake_cost": 0, "grade": grade}
    claim = EvaluatedClaim.model_validate({**row, **unmarked})
    marks = {
        "right": is_right(*answers(claim)),
        "mistake_cost": mistake_cost(*answers(claim)),
    }
    return claim.model_copy(update=marks)


def score(listed: list[EvaluatedClaim]) -> Scores:
    """Work out an evaluation's measures from its claims."""
    return Scores(
        **run_scores([answers(claim) for claim in listed]),
        grade=average([claim.grade and claim.grade.score for claim in listed]),
        cost_per_claim=sum(claim.cost for claim in listed) / len(listed),
        seconds_per_claim=sum(claim.seconds for claim in listed) / len(listed),
    )


def details(row: RowMapping, listed: list[EvaluatedClaim]) -> dict[str, Any]:
    """Return an evaluation's record with its claims, and its scores once ended."""
    return {
        **run_facts(row, listed),
        "claim_count": len(listed),
        "decided_count": sum(claim.decision is not None for claim in listed),
        "judge_cost": sum(claim.grade.cost for claim in listed if claim.grade),
        "scores": None if row["status"] == "running" else score(listed),
    }


def select_evaluated() -> Select[Any]:
    """Select every evaluation's claims with the agent's and the handler's answers."""
    copied_from = run_claims.c.copied_from
    return (
        select_run_claims()
        .add_columns(
            copied_from,
            decisions.c.reason,
            decisions.c.section,
            handler_decisions.c.decision.label("handler_decision"),
            handler_decisions.c.payout.label("handler_payout"),
            handler_decisions.c.reason.label("handler_reason"),
            handler_decisions.c.reference.label("handler_reference"),
            *grades.c,
        )
        .outerjoin(grades, grades.c.claim_id == claims.c.claim_id)
        .join(handler_decisions, handler_decisions.c.claim_id == copied_from)
    )


@handler_routes.post(
    "/agent/evaluations", operation_id="request_evaluation", status_code=202
)
def request_evaluation(asked: EvaluationRequest) -> EvaluationRequest:
    """Ask the agent's service to start an evaluation on a labelled set of claims."""
    agent_service.start_evaluation(asked.agents, asked.claim_set, asked.tiny)
    return asked


def claims_in(db: Connection, claim_set: ClaimSet) -> int:
    """Count the claims in a labelled set."""
    mine = handler_decisions.c.claim_set == claim_set
    counted = select(func.count()).select_from(handler_decisions).where(mine)
    return db.execute(counted).scalar_one()


def add_evaluation(
    db: Connection, asked: EvaluationRequest, version: Version, round_id: int | None
) -> int:
    """Start an evaluation of a version on its own copies, in the caller's transaction.

    It works a labelled set, or its tiny claims, in a round of the improver or none.
    Return its run's id.
    """
    source = SOURCES[asked.claim_set]
    # The columns of a claim as submitted, so a copy never has a status or decision.
    record = [source.c[column.name] for column in held_out_claims.c]
    chosen = (
        select(*record)
        .join(handler_decisions, handler_decisions.c.claim_id == source.c.claim_id)
        .where(handler_decisions.c.claim_set == asked.claim_set)
        .order_by(source.c.submitted_on, source.c.claim_id)
    )
    if asked.tiny:
        chosen = chosen.where(handler_decisions.c.tiny)
    originals = db.execute(chosen).mappings().all()
    run_id = create_run(
        db,
        "evaluation",
        asked.agents,
        version,
        claim_set=asked.claim_set,
        tiny=asked.tiny,
        round_id=round_id,
    )
    copies = [
        {**original, "claim_id": copy_id(run_id, position)}
        for position, original in enumerate(originals, start=1)
    ]
    add_copies(db, run_id, copies)
    listed = [
        {"claim_id": copy["claim_id"], "copied_from": original["claim_id"]}
        for copy, original in zip(copies, originals, strict=True)
    ]
    add_run_claims(db, run_id, listed)
    return run_id


@agent_routes.post("/evaluations", operation_id="start_evaluation")
def start_evaluation(asked: EvaluationRequest, db: Db) -> Run:
    """Start an evaluation of the current version on a labelled set of claims."""
    with db.begin():
        return load_run(db, add_evaluation(db, asked, current_version(db), None))


def load_evaluated(db: Connection, run_id: int) -> list[EvaluatedClaim]:
    """Read an evaluation's claims, each beside the handler's decision."""
    mine = select_evaluated().where(run_claims.c.run_id == run_id)
    return [evaluated(claim) for claim in db.execute(mine).mappings()]


def explanations(claim: EvaluatedClaim) -> tuple[AgentsAnswer | None, HandlersAnswer]:
    """Pair how the agent explained its decision with how the handler did."""
    handler = HandlersAnswer(
        claim.handler_decision, claim.handler_reason, claim.handler_reference
    )
    if claim.decision is None:
        return None, handler
    agent = AgentsAnswer(claim.decision, claim.reason or "", claim.section or "")
    return agent, handler


def why_cut_short(
    db: Connection, run_id: int, listed: list[EvaluatedClaim]
) -> str | None:
    """Say why an evaluation ended before its claims did, or None if it didn't.

    A round that spent its limit on the last claims still finishes its evaluation.
    """
    unworked = any(claim.status == "waiting" for claim in listed)
    return why_no_claim(db, run_id) if unworked else None


@agent_routes.post("/evaluations/{run_id}/finish", operation_id="finish_evaluation")
def finish_evaluation(run_id: int, db: Db) -> Run:
    """Record that an evaluation ended, and grade its explanations if it's complete."""
    with db.begin():
        require_running(db, run_id)
        listed = load_evaluated(db, run_id)
        why = why_cut_short(db, run_id, listed)
        if why:
            end_run(db, run_id, "stopped", now(), why)
            return load_run(db, run_id)
    finished_at = now()
    # The judge takes a few seconds, so no transaction is open while it works. The
    # one model of a student on free models leaves the claims not graded.
    judged = {claim.claim_id: explanations(claim) for claim in listed}
    graded = {} if only_model() else judge.grade_claims(judged)
    with db.begin():
        require_running(db, run_id)
        if graded:
            rows = [
                {"claim_id": c, **grade.model_dump()} for c, grade in graded.items()
            ]
            db.execute(insert(grades), rows)
        end_run(db, run_id, "finished", finished_at)
        return load_run(db, run_id)


@handler_routes.get("/evaluations", operation_id="list_evaluations")
def list_evaluations(db: StatementDb) -> list[Evaluation]:
    """List the evaluations, newest first, with their measures once they end."""
    rows = db.execute(select_evaluated()).mappings()
    listed = {
        run_id: [evaluated(row) for row in group]
        for run_id, group in groupby(rows, key=lambda row: row["run_id"])
    }
    newest = db.execute(EVALUATIONS.order_by(runs.c.run_id.desc())).mappings()
    return [
        Evaluation.model_validate(details(row, listed[row["run_id"]])) for row in newest
    ]


@handler_routes.get("/evaluations/{run_id}", operation_id="get_evaluation")
def get_evaluation(run_id: int, db: StatementDb) -> EvaluationDetails:
    """Read an evaluation with each claim beside the handler's decision."""
    row = found(db, EVALUATIONS.where(runs.c.run_id == run_id), f"Evaluation {run_id}")
    return EvaluationDetails.model_validate(details(row, load_evaluated(db, run_id)))


def in_rounds() -> ColumnElement[bool]:
    """Match the evaluations a version's scores count: whole sets that rounds ran."""
    return runs.c.round_id.is_not(None) & (runs.c.status == "finished")


def rounds_scores(
    db: Connection, *only: ColumnElement[bool]
) -> dict[tuple[int, ClaimSet], list[Scores]]:
    """Score the evaluations that count, by the version and the set they ran on."""
    counted = db.execute(select(runs).where(in_rounds(), *only)).mappings().all()
    mine = run_claims.c.run_id.in_([run["run_id"] for run in counted])
    by_run: defaultdict[int, list[EvaluatedClaim]] = defaultdict(list)
    for row in db.execute(select_evaluated().where(mine)).mappings():
        by_run[row["run_id"]].append(evaluated(row))
    scored: defaultdict[tuple[int, ClaimSet], list[Scores]] = defaultdict(list)
    for run in counted:
        scored[run["version"], run["claim_set"]].append(score(by_run[run["run_id"]]))
    return scored


def scores_of(db: Connection, version: int) -> SetScores:
    """Average a version's scores on each set, over the evaluations its rounds ran."""
    scored = rounds_scores(db, runs.c.version == version)
    return SetScores(
        evaluation=average_scores(scored.get((version, "evaluation"), [])),
        held_out=average_scores(scored.get((version, "held_out"), [])),
    )


def reviewed(claim: EvaluatedClaim) -> ReviewedClaim:
    """Show the improver a claim: both sides' answers and the judge's grade."""
    return ReviewedClaim(
        claim_id=claim.copied_from,
        summary=claim.summary,
        agent=AgentsSide(
            decision=claim.decision,
            payout=claim.payout,
            reason=claim.reason,
            section=claim.section,
        ),
        handler=HandlersSide(
            decision=claim.handler_decision,
            payout=claim.handler_payout,
            reason=claim.handler_reason,
            reference=claim.handler_reference,
        ),
        judge=claim.grade,
    )


def claims_to_review(db: Connection, version: int) -> ReviewedClaims:
    """List what a version got wrong and explained least well, for the improver.

    They come from its latest evaluation on the evaluation set. The held-out set's
    claims are never shown.
    """
    latest = db.execute(
        select(func.max(runs.c.run_id)).where(
            in_rounds(), runs.c.version == version, runs.c.claim_set == "evaluation"
        )
    ).scalar()
    listed = load_evaluated(db, latest) if latest else []
    right = [
        (claim.grade.score, claim) for claim in listed if claim.right and claim.grade
    ]
    weakest = sorted(right, key=lambda graded: graded[0])[:WEAKEST]
    return ReviewedClaims(
        wrong=[reviewed(claim) for claim in listed if not claim.right],
        explained_least_well=[reviewed(claim) for _, claim in weakest],
    )


@handler_routes.get("/scores", operation_id="list_version_scores")
def list_version_scores(db: StatementDb) -> list[VersionScores]:
    """List each version's average scores, over the evaluations that rounds ran."""
    scored = rounds_scores(db)
    return [
        VersionScores(
            version=version,
            evaluation=average_scores(scored.get((version, "evaluation"), [])),
            held_out=average_scores(scored.get((version, "held_out"), [])),
            held_out_runs=len(scored.get((version, "held_out"), [])),
        )
        for version in sorted({version for version, _ in scored})
    ]
