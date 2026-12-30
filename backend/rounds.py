"""The improver's rounds: starting one, its proposals, its verdict and its end.

A round records everything here, and only here does a proposal become a version. Our
rule and the spending limit are applied to the backend's own records, never to what
the improver says.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import (
    Connection,
    RowMapping,
    insert,
    select,
    update,
)

from backend import agent_service
from backend.auth import AGENT_ONLY, HANDLER_ONLY, Senior, require_senior
from backend.claims import money
from backend.configuration import (
    add_recipe,
    add_version,
    configuration_change,
    current_version,
    latest_recipe,
    load_recipe,
    load_version,
    recipe_change,
    set_version_status,
)
from backend.db import Db, StatementDb, found, now
from backend.evaluations import (
    add_evaluation,
    claims_in,
    claims_to_review,
    scores_of,
)
from backend.models import (
    AllowedModel,
    ApprovalInput,
    ChangeProposal,
    ClaimSet,
    Configuration,
    EarlierRound,
    EvaluationRequest,
    Handler,
    ImproverCallInput,
    ModelChoice,
    Proposal,
    ProposalDecision,
    ProposalInput,
    RejectionInput,
    Results,
    Round,
    RoundBrief,
    RoundCost,
    RoundEvaluation,
    RoundInput,
    RoundStarted,
    Run,
    Settings,
    Stage,
    StopInput,
    Verdict,
    WaitingProposal,
)
from backend.runs import load_run
from backend.scoring import RULE, keep
from backend.settings import (
    DEFAULT_EFFORT,
    allowed_models,
    current_settings,
    only_model,
)
from backend.spending import estimate, left, round_costs, why_ended
from backend.tables import handlers, improver_calls, proposals, rounds, runs, versions

INSTRUCTIONS = Path(__file__).parent / "instructions" / "improver.md"
IMPROVER = "The improver"
IMPROVERS_MODEL = ModelChoice(model="openai/gpt-6-luna", effort="medium")
# What a version is tested on before our rule can judge it.
TESTS: tuple[ClaimSet, ...] = ("evaluation", "held_out", "held_out")

agent_routes = APIRouter(dependencies=AGENT_ONLY)
handler_routes = APIRouter(dependencies=HANDLER_ONLY)


def load_round(db: Connection, round_id: int) -> RowMapping:
    """Read a round's own record, or answer 404."""
    wanted = select(rounds).where(rounds.c.round_id == round_id)
    return found(db, wanted, f"Round {round_id}")


def lock_open(db: Connection, round_id: int) -> RowMapping:
    """Read a round to change it, holding others off, or refuse once it is over."""
    held = select(rounds.c.round_id).where(rounds.c.round_id == round_id)
    db.execute(held.with_for_update())
    row = load_round(db, round_id)
    if row["status"] != "open":
        raise HTTPException(409, f"Round {round_id} is {row['status']}")
    return row


def change_round(db: Connection, round_id: int, **values: Any) -> None:
    """Change a round's record, in the caller's transaction."""
    changed = update(rounds).where(rounds.c.round_id == round_id)
    db.execute(changed.values(values))


def waiting_proposal(db: Connection, round_id: int) -> RowMapping | None:
    """Read the proposal that waits for a handler, if one does."""
    waiting = select(proposals).where(
        proposals.c.round_id == round_id, proposals.c.status == "waiting"
    )
    return db.execute(waiting).mappings().first()


def models_of(row: RowMapping) -> list[AllowedModel]:
    """Return the models allowed when a round started."""
    return [AllowedModel.model_validate(model) for model in row["models"]]


def still_to_run(done: Sequence[RowMapping], version: int) -> list[ClaimSet]:
    """List the evaluations a version still lacks, from the ones rounds ran."""
    lacking = list(TESTS)
    for run in done:
        counts = run["version"] == version and run["status"] == "finished"
        if counts and run["claim_set"] in lacking:
            lacking.remove(run["claim_set"])
    return lacking


def rounds_runs(db: Connection) -> Sequence[RowMapping]:
    """Read the evaluations that every round ran, oldest first."""
    ran = select(runs).where(runs.c.round_id.is_not(None)).order_by(runs.c.run_id)
    return db.execute(ran).mappings().all()


def under_test(row: RowMapping) -> int | None:
    """Return the version a round is testing: its new one, until our rule judges it."""
    if row["version"] is None:
        return row["base_version"]
    return row["version"] if row["kept"] is None else None


def cut_short(done: Sequence[RowMapping], round_id: int, version: int) -> bool:
    """Say whether an evaluation of a version was stopped in this round."""
    return any(
        run["round_id"] == round_id
        and run["version"] == version
        and run["status"] == "stopped"
        for run in done
    )


def end_round(db: Connection, row: RowMapping, why_stopped: str | None) -> None:
    """End a round, and let go of a version our rule never judged."""
    round_id = row["round_id"]
    if row["version"] is not None and row["kept"] is None:
        if why_stopped:
            set_version_status(db, row["version"], "abandoned")
        else:
            version, done = row["version"], rounds_runs(db)
            lacking = still_to_run(done, version)
            why = why_not_tested(db, row, version, done, lacking)
            roll_back(db, row, why or "The improver ended the round without testing it")
    withdrawn = update(proposals).where(
        proposals.c.round_id == round_id, proposals.c.status == "waiting"
    )
    db.execute(withdrawn.values({"status": "withdrawn"}))
    ended = {
        "status": "stopped" if why_stopped else "finished",
        "finished_at": now(),
        "why_stopped": why_stopped,
    }
    change_round(db, round_id, **ended)


def roll_back(db: Connection, row: RowMapping, why: str) -> None:
    """Roll back a version that can't be judged by its scores."""
    before = scores_of(db, row["base_version"]).held_out
    set_version_status(db, row["version"], "rolled_back")
    change_round(
        db,
        row["round_id"],
        kept=False,
        why=why,
        scores_before=before and before.model_dump(),
    )


def load_senior(db: Connection, handler_id: str) -> Handler:
    """Read the handler the service names, who must be one who can approve."""
    row = found(
        db,
        select(handlers).where(handlers.c.handler_id == handler_id),
        f"Handler {handler_id}",
    )
    return require_senior(Handler.model_validate(dict(row)))


def stage_of(
    row: RowMapping, done: Sequence[RowMapping], waiting: RowMapping | None
) -> tuple[Stage, int | None]:
    """Say where a round has got to, and which of a version's evaluations it is on."""
    if row["status"] != "open":
        return row["status"], None
    if waiting:
        change = waiting["kind"] == "change"
        return "change_waiting" if change else "recipe_waiting", None
    version = under_test(row)
    if version is None:
        return "improving", None
    lacking = still_to_run(done, version)
    number = len(TESTS) - max(len(lacking), 1) + 1
    if row["version"] is None:
        return ("first_evaluations", number) if lacking else ("improving", None)
    started = any(run["version"] == version for run in done)
    return ("evaluations", number) if started else ("improving", None)


def show_waiting(db: Connection, row: RowMapping, asked: RowMapping) -> WaitingProposal:
    """Show what a proposal changes, from the version it would replace."""
    if asked["kind"] == "change":
        runs_on = ModelChoice(model=asked["model"], effort=asked["effort"])
        before = load_version(db, row["base_version"])
        change = configuration_change(before, runs_on, asked["text"])
    else:
        change = recipe_change(load_recipe(db, row["recipe_version"]), asked["text"])
    return WaitingProposal.model_validate(
        {
            **{name: asked[name] for name in ("proposal_id", "kind", "reason")},
            "change": change,
        }
    )


@dataclass(frozen=True)
class Records:
    """What every round did: its proposals, its evaluations and its cost."""

    proposals: dict[int, list[RowMapping]]
    evaluations: Sequence[RowMapping]
    costs: dict[int, RoundCost]
    names: dict[str, str]


def read_records(db: Connection) -> Records:
    """Read what every round did, in one query for each kind of record."""
    made: defaultdict[int, list[RowMapping]] = defaultdict(list)
    every = select(proposals).order_by(proposals.c.proposal_id)
    for row in db.execute(every).mappings():
        made[row["round_id"]].append(row)
    named = select(handlers.c.handler_id, handlers.c.name)
    names = {handler_id: name for handler_id, name in db.execute(named)}
    return Records(made, rounds_runs(db), round_costs(db), names)


def full_round(db: Connection, row: RowMapping, records: Records) -> Round:
    """Put together a round's record, its proposals, its evaluations and its cost."""
    made, done = records.proposals[row["round_id"]], records.evaluations
    names = records.names
    waiting = next((asked for asked in made if asked["status"] == "waiting"), None)
    stage, evaluation = stage_of(row, done, waiting)
    approved = [
        asked["reason"]
        for asked in made
        if asked["kind"] == "change" and asked["status"] == "approved"
    ]
    return Round.model_validate(
        {
            **row,
            "stage": stage,
            "evaluation": evaluation,
            "reason": approved[0] if approved else None,
            "proposals": [
                Proposal.model_validate(
                    {**asked, "decided_by": names.get(asked["decided_by"])}
                )
                for asked in made
            ],
            "waiting": show_waiting(db, row, waiting) if waiting else None,
            "evaluations": [
                RoundEvaluation.model_validate(dict(run))
                for run in done
                if run["round_id"] == row["round_id"]
            ],
            "cost": records.costs[row["round_id"]],
            "started_by": names[row["started_by"]],
        }
    )


@handler_routes.get("/rounds", operation_id="list_rounds")
def list_rounds(db: StatementDb) -> list[Round]:
    """List the improver's rounds, newest first, each with where it has got to."""
    newest = select(rounds).order_by(rounds.c.round_id.desc())
    listed = db.execute(newest).mappings().all()
    records = read_records(db)
    return [full_round(db, row, records) for row in listed]


@handler_routes.post("/agent/rounds", operation_id="request_round", status_code=202)
def request_round(handler: Senior) -> Handler:
    """Ask the agent's service to start a round for the signed-in handler."""
    agent_service.start_round(handler.handler_id)
    return handler


@handler_routes.post(
    "/agent/rounds/{round_id}/approval",
    operation_id="request_approval",
    status_code=202,
)
def request_approval(
    round_id: int, asked: ApprovalInput, handler: Senior
) -> ApprovalInput:
    """Pass the signed-in handler's approval of a proposal to the agent's service."""
    agent_service.approve(round_id, asked.proposal_id, handler.handler_id)
    return asked


@handler_routes.post(
    "/agent/rounds/{round_id}/rejection",
    operation_id="request_rejection",
    status_code=202,
)
def request_rejection(
    round_id: int, asked: RejectionInput, handler: Senior
) -> RejectionInput:
    """Pass the signed-in handler's rejection, with its reason, to the service."""
    agent_service.reject(round_id, asked.proposal_id, handler.handler_id, asked.reason)
    return asked


@agent_routes.post("/rounds", operation_id="start_round")
def start_round(asked: RoundInput, db: Db) -> RoundStarted:
    """Start a round for a handler, on the settings and models as they are now."""
    with db.begin():
        load_senior(db, asked.handler_id)
        going = select(rounds.c.round_id).where(rounds.c.status == "open")
        if (round_id := db.execute(going).scalar()) is not None:
            raise HTTPException(409, f"Round {round_id} is still open")
        values = {
            "status": "open",
            "thread_id": str(uuid.uuid4()),
            "recipe_version": latest_recipe(db).version,
            "base_version": current_version(db).version,
            "settings": current_settings(db).model_dump(),
            "models": [model.model_dump() for model in allowed_models()],
            "started_by": asked.handler_id,
            "started_at": now(),
        }
        added = insert(rounds).values(values).returning(rounds.c.round_id)
        return RoundStarted(round_id=db.execute(added).scalar_one())


@agent_routes.get("/rounds/{round_id}/brief", operation_id="get_round_brief")
def get_round_brief(round_id: int, db: StatementDb) -> RoundBrief:
    """Read what the improver needs for a round, and whether it may go on."""
    row = load_round(db, round_id)
    recipe = load_recipe(db, row["recipe_version"]).recipe
    only = only_model()
    runs_on = (
        ModelChoice(model=only, effort=DEFAULT_EFFORT) if only else IMPROVERS_MODEL
    )
    return RoundBrief(
        round_id=round_id,
        thread_id=row["thread_id"],
        may_go_on=why_ended(db, round_id) is None,
        instructions=f"{INSTRUCTIONS.read_text(encoding='utf-8')}\n{recipe}",
        models=models_of(row),
        version=row["version"],
        **runs_on.model_dump(),
    )


@agent_routes.post("/rounds/{round_id}/calls", operation_id="add_improver_call")
def add_improver_call(
    round_id: int, call: ImproverCallInput, db: StatementDb
) -> RoundCost:
    """Record an improver model call's tokens and cost, even once its round is over."""
    load_round(db, round_id)
    db.execute(insert(improver_calls).values(round_id=round_id, **call.model_dump()))
    return round_costs(db)[round_id]


@agent_routes.get("/rounds/{round_id}/results", operation_id="read_results")
def read_results(round_id: int, db: StatementDb) -> Results:
    """Read how the current version does, its mistakes and what the round works to."""
    row = load_round(db, round_id)
    current = current_version(db)
    settings = Settings.model_validate(row["settings"])
    return Results(
        current_version=Configuration(**current.model_dump()),
        scores=scores_of(db, current.version),
        evaluation_set=claims_to_review(db, current.version),
        earlier_rounds=earlier_rounds(db, round_id),
        settings=settings,
        rule=RULE,
        spending_left=left(db, round_id, settings.round_limit),
        models_allowed=models_of(row),
    )


def earlier_rounds(db: Connection, round_id: int) -> list[EarlierRound]:
    """List what the rounds before this one tried and how it went, oldest first."""
    before = (
        select(rounds, versions.c.model, versions.c.effort, versions.c.reason)
        .outerjoin(versions, versions.c.version == rounds.c.version)
        .where(rounds.c.round_id < round_id)
        .order_by(rounds.c.round_id)
    )
    refused = select(proposals.c.round_id, proposals.c.answer).where(
        proposals.c.status == "rejected"
    )
    rejections: defaultdict[int, list[str]] = defaultdict(list)
    for rejected_in, answer in db.execute(refused):
        rejections[rejected_in].append(answer)
    return [
        EarlierRound.model_validate(
            {
                **row,
                "held_out_before": row["scores_before"],
                "held_out_after": row["scores_after"],
                "rejections": rejections[row["round_id"]],
            }
        )
        for row in db.execute(before).mappings()
    ]


@agent_routes.post(
    "/rounds/{round_id}/evaluations", operation_id="start_round_evaluation"
)
def start_round_evaluation(round_id: int, db: Db) -> Run | None:
    """Start the next evaluation the round needs, or none when it can run no more."""
    with db.begin():
        row = lock_open(db, round_id)
        version, done = under_test(row), rounds_runs(db)
        lacking = still_to_run(done, version) if version else []
        if version is None or not lacking:
            return None
        why = why_not_tested(db, row, version, done, lacking)
        if why:
            if version == row["base_version"]:
                end_round(db, row, why)
            return None
        settings = Settings.model_validate(row["settings"])
        asked = EvaluationRequest(
            agents=settings.evaluation_agents, claim_set=lacking[0], tiny=False
        )
        tested = load_version(db, version)
        return load_run(db, add_evaluation(db, asked, tested, round_id))


def why_not_tested(
    db: Connection,
    row: RowMapping,
    version: int,
    done: Sequence[RowMapping],
    lacking: Sequence[ClaimSet],
) -> str | None:
    """Say why the round's limit rules out a version's evaluations, if it does."""
    limit = row["settings"]["round_limit"]
    if cut_short(done, row["round_id"], version):
        return f"The round's limit of {money(limit)} ran out during the evaluations"
    remaining = left(db, row["round_id"], limit)
    likely = estimate(
        db,
        sum(claims_in(db, claim_set) for claim_set in lacking),
        load_version(db, version),
        load_version(db, row["base_version"]),
        models_of(row),
    )
    if remaining == 0 or likely > remaining:
        return (
            f"Its evaluations would cost about ${likely:.4f}, and ${remaining:.4f} of"
            f" the round's limit of {money(limit)} is left"
        )
    return None


@agent_routes.post("/rounds/{round_id}/verdict", operation_id="settle_round")
def settle_round(round_id: int, db: Db) -> Verdict:
    """Keep the round's new version or roll it back, by our rule."""
    with db.begin():
        row = lock_open(db, round_id)
        version = row["version"]
        if version is None or row["kept"] is not None:
            raise HTTPException(
                409, "There's no new version to evaluate. Propose a change first"
            )
        done = rounds_runs(db)
        lacking = still_to_run(done, version)
        after = scores_of(db, version)
        if lacking:
            why = why_not_tested(db, row, version, done, lacking)
            if why is None:
                raise HTTPException(409, f"Version {version} is still being evaluated")
            roll_back(db, row, why)
        else:
            judge_version(db, row)
        judged = load_round(db, round_id)
        return Verdict(
            version=version,
            kept=judged["kept"],
            why=judged["why"],
            current_version=current_version(db).version,
            held_out_before=judged["scores_before"],
            held_out_after=judged["scores_after"],
            evaluation_after=after.evaluation,
        )


def judge_version(db: Connection, row: RowMapping) -> None:
    """Apply our rule to a version's held-out averages, and record the verdict."""
    before = scores_of(db, row["base_version"]).held_out
    after = scores_of(db, row["version"]).held_out
    if before is None or after is None:
        raise RuntimeError(f"Round {row['round_id']} has no held-out scores to compare")
    kept, why = keep(after, before, Settings.model_validate(row["settings"]))
    set_version_status(db, row["version"], "kept" if kept else "rolled_back")
    change_round(
        db,
        row["round_id"],
        kept=kept,
        why=why,
        scores_before=before.model_dump(),
        scores_after=after.model_dump(),
    )


@agent_routes.post("/rounds/{round_id}/proposals", operation_id="add_proposal")
def add_proposal(round_id: int, asked: ProposalInput, db: Db) -> Proposal:
    """Record what the improver proposes, to wait for a handler. It changes nothing."""
    with db.begin():
        row = lock_open(db, round_id)
        if waiting_proposal(db, round_id):
            raise HTTPException(409, f"Round {round_id} already has a proposal waiting")
        values: dict[str, Any] = {
            "round_id": round_id,
            "status": "waiting",
            "proposed_at": now(),
            "kind": asked.kind,
            "reason": asked.reason,
        }
        if isinstance(asked, ChangeProposal):
            require_allowed(row, asked)
            choice = {"model": asked.model, "effort": asked.effort}
            values |= {"text": asked.instructions, **choice}
        else:
            values["text"] = asked.recipe
        added = insert(proposals).values(values)
        saved = db.execute(added.returning(proposals)).mappings().one()
        return Proposal.model_validate(dict(saved))


def require_allowed(row: RowMapping, asked: ChangeProposal) -> None:
    """Refuse a second change in a round, or one outside the models allowed."""
    if row["version"] is not None:
        raise HTTPException(409, "This round has already tried a new version")
    if not any(
        asked.model == model.model and asked.effort in model.efforts
        for model in models_of(row)
    ):
        raise HTTPException(409, f"{asked.model} at {asked.effort} isn't allowed")


@agent_routes.post("/rounds/{round_id}/decision", operation_id="decide_proposal")
def decide_proposal(round_id: int, given: ProposalDecision, db: Db) -> Proposal:
    """Record a handler's answer to a proposal; an approval saves it as a version."""
    with db.begin():
        row = lock_open(db, round_id)
        handler = load_senior(db, given.handler_id)
        waiting = waiting_proposal(db, round_id)
        if waiting is None or waiting["proposal_id"] != given.proposal_id:
            raise HTTPException(409, "That proposal isn't waiting for an answer")
        if given.approved:
            save_approved(db, row, waiting, handler)
        decided = {
            "status": "approved" if given.approved else "rejected",
            "decided_by": handler.handler_id,
            "decided_at": now(),
            "answer": given.reason,
        }
        mine = update(proposals).where(proposals.c.proposal_id == given.proposal_id)
        answered = mine.values(decided)
        saved = db.execute(answered.returning(proposals)).mappings().one()
        return Proposal.model_validate({**saved, "decided_by": handler.name})


def save_approved(
    db: Connection, row: RowMapping, approved: RowMapping, handler: Handler
) -> None:
    """Save the text the handler saw as a version, in the caller's transaction."""
    made = {
        "reason": approved["reason"],
        "proposed_by": IMPROVER,
        "approved_by": handler.handler_id,
        "created_at": now(),
    }
    if approved["kind"] == "recipe":
        add_recipe(db, approved["text"], row["recipe_version"], made)
        return
    choice = ModelChoice(model=approved["model"], effort=approved["effort"])
    version = add_version(db, choice, approved["text"], row["base_version"], made)
    change_round(db, row["round_id"], version=version)


@agent_routes.post("/rounds/{round_id}/finish", operation_id="finish_round")
def finish_round(round_id: int, db: Db) -> RoundStarted:
    """Record that the improver has nothing more to do in a round."""
    with db.begin():
        end_round(db, lock_open(db, round_id), None)
        return RoundStarted(round_id=round_id)


@handler_routes.post("/rounds/{round_id}/stop", operation_id="stop_round")
def stop_round(round_id: int, handler: Senior, db: Db) -> RoundStarted:
    """Stop an open round as the signed-in handler; the claims in hand still finish."""
    with db.begin():
        end_round(db, lock_open(db, round_id), f"Stopped by {handler.name}")
        return RoundStarted(round_id=round_id)


@agent_routes.post("/rounds/stop", operation_id="stop_rounds")
def stop_rounds(stop: StopInput, db: Db) -> list[int]:
    """Stop a round whose work broke off; one waiting for a handler goes on waiting."""
    with db.begin():
        going = select(rounds).where(rounds.c.status == "open")
        broken = [
            row
            for row in db.execute(going).mappings().all()
            if waiting_proposal(db, row["round_id"]) is None
        ]
        for row in broken:
            end_round(db, row, stop.why)
        return [row["round_id"] for row in broken]
