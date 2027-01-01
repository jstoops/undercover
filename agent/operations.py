"""What the app can ask of the agent: what each operation takes and does."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from agent import api, dispatcher, harness, improver_api
from agent.background import Work
from agent.improver import Improver


class Operation(BaseModel):
    """A payload, which has every input its operation takes and no other."""

    model_config = ConfigDict(extra="forbid")


class Health(Operation):
    """Say whether the agent is ready."""

    operation: Literal["health"]


class WorkRun(Operation):
    """Work the claims of a dispatch or an evaluation."""

    operation: Literal["work_run"]
    run_id: int


class WorkRound(Operation):
    """Work a new round of the improver."""

    operation: Literal["work_round"]
    round_id: int


class CarryRoundOn(Operation):
    """Work a round on from a handler's review of a proposal."""

    operation: Literal["carry_round_on"]
    round_id: int
    proposal_id: int


class ResumeClaim(Operation):
    """Carry on a claim that a handler has answered."""

    operation: Literal["resume_claim"]
    claim_id: str


Asked = Health | WorkRun | WorkRound | CarryRoundOn | ResumeClaim
PAYLOAD: TypeAdapter[Asked] = TypeAdapter(
    Annotated[Asked, Field(discriminator="operation")]
)


def take(
    asked: WorkRun | WorkRound | CarryRoundOn | ResumeClaim, claims: harness.ClaimAgent
) -> Work:
    """Check an operation by the app's records and return its work, or refuse it."""
    match asked:
        case WorkRun():
            return work_run(asked.run_id, claims)
        case WorkRound():
            return work_round(asked.round_id, claims)
        case CarryRoundOn():
            return carry_round_on(asked.round_id, asked.proposal_id, claims)
        case ResumeClaim():
            return resume_claim(asked.claim_id, claims)


def work_run(run_id: int, claims: harness.ClaimAgent) -> Work:
    """Take a run that the app has started."""
    run = api.get_run(run_id)
    if run["status"] != "running":
        raise api.Refused(f"Run {run_id} is {run['status']}")
    return Work(
        f"Run {run_id}",
        lambda: dispatcher.work_run(run, claims),
        keep=lambda: api.keep_run(run_id),
        fail=lambda why: api.fail_run(run_id, why),
    )


def open_round(round_id: int) -> api.Json:
    """Read the brief of a round that is open, or refuse one that is over."""
    brief = improver_api.get_brief(round_id)
    if brief["status"] != "open":
        raise api.Refused(f"Round {round_id} is {brief['status']}")
    return brief


def work_round(round_id: int, claims: harness.ClaimAgent) -> Work:
    """Take a round that the app has opened."""
    open_round(round_id)
    return Work(
        f"Round {round_id}",
        lambda: Improver(claims).begin(round_id),
        keep=lambda: improver_api.keep_round(round_id),
        fail=lambda why: improver_api.fail_round(round_id, why),
    )


def carry_round_on(round_id: int, proposal_id: int, claims: harness.ClaimAgent) -> Work:
    """Take a round on from the review that the app has recorded."""
    review = open_round(round_id)["review"]
    if review is None or review["proposal_id"] != proposal_id:
        raise api.Refused(f"Proposal {proposal_id} has no review to carry on from")
    return Work(
        f"Round {round_id}",
        lambda: Improver(claims).carry_on(
            round_id, review["approved"], review["reason"]
        ),
        keep=lambda: improver_api.keep_round(round_id),
        fail=lambda why: improver_api.fail_round(round_id, why),
    )


def resume_claim(claim_id: str, claims: harness.ClaimAgent) -> Work:
    """Take a claim that a handler has answered, which goes beside anything else."""
    claim = claims.take_answer(claim_id)
    return Work(
        f"Claim {claim_id}",
        lambda: claims.work(claim, None),
        keep=lambda: api.keep_claim(claim_id),
    )
