"""What the app can ask of the agent: what each operation takes, checks and then does.

The dispatches, evaluations and rounds go one at a time, and a resumed claim goes
beside anything.
"""

from collections.abc import Callable
from threading import Lock
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from agent import api, dispatcher, harness, improver_api
from agent.background import Work, stop_everything
from agent.improver import Improver


class Operation(BaseModel):
    """A payload, which has every input its operation takes and no other."""

    model_config = ConfigDict(extra="forbid")


class Health(Operation):
    """Say whether the agent is ready."""

    operation: Literal["health"]


class StartDispatch(Operation):
    """Work the queue, with up to so many claim agents at once."""

    operation: Literal["start_dispatch"]
    agents: int


class StartEvaluation(Operation):
    """Work a labelled set of claims, or just its tiny ones."""

    operation: Literal["start_evaluation"]
    agents: int
    claim_set: str
    tiny: bool


class StartRound(Operation):
    """Work a round of the improver for a handler."""

    operation: Literal["start_round"]
    handler_id: str


class Approve(Operation):
    """Record a handler's approval of a proposal, and work its round on."""

    operation: Literal["approve"]
    round_id: int
    proposal_id: int
    handler_id: str


class Reject(Operation):
    """Record a handler's rejection of a proposal, and work its round on."""

    operation: Literal["reject"]
    round_id: int
    proposal_id: int
    handler_id: str
    reason: str


class ResumeClaim(Operation):
    """Carry on a claim that a handler has answered."""

    operation: Literal["resume_claim"]
    claim_id: str


Asked = (
    Health
    | StartDispatch
    | StartEvaluation
    | StartRound
    | Approve
    | Reject
    | ResumeClaim
)
PAYLOAD: TypeAdapter[Asked] = TypeAdapter(
    Annotated[Asked, Field(discriminator="operation")]
)


class Desk:
    """Does one thing at a time, and says what it is to anything it refuses."""

    def __init__(self) -> None:
        self.running = Lock()
        self.name = "Something else"

    def take(self, asked: Asked, claims: harness.ClaimAgent) -> Work:
        """Check an operation and return its work, or refuse it with the reason."""
        if isinstance(asked, ResumeClaim):
            return resume(asked.claim_id, claims)
        if not self.running.acquire(blocking=False):
            raise api.Refused(f"{self.name} is running. Try again once it ends")
        self.name = NAMES.get(asked.operation, "The improver")
        try:
            do = prepare(asked, claims)
        except BaseException:
            self.running.release()
            raise
        return Work(self.name, do, fail=stop_everything, ended=self.running.release)


NAMES = {"start_dispatch": "A dispatch", "start_evaluation": "An evaluation"}


def prepare(asked: Asked, claims: harness.ClaimAgent) -> Callable[[], None]:
    """Record what a handler asked of the improver, and return what is left to do."""
    match asked:
        case StartDispatch():
            return lambda: dispatcher.work_run(api.start_dispatch(asked.agents), claims)
        case StartEvaluation():
            chosen = (asked.agents, asked.claim_set, asked.tiny)
            return lambda: dispatcher.work_run(api.start_evaluation(*chosen), claims)
        case StartRound():
            round_id = improver_api.start_round(asked.handler_id)
            return lambda: Improver(claims).begin(round_id)
        case Approve() | Reject():
            reason = asked.reason if isinstance(asked, Reject) else None
            approved = isinstance(asked, Approve)
            answer = {"approved": approved, "reason": reason}
            given = asked.model_dump(include={"proposal_id", "handler_id"}) | answer
            improver_api.decide_proposal(asked.round_id, given)
            return lambda: Improver(claims).carry_on(asked.round_id, approved, reason)
        case _:
            raise ValueError(f"{asked.operation} has no work of its own")


def resume(claim_id: str, claims: harness.ClaimAgent) -> Work:
    """Take a claim that a handler has answered, to carry on beside anything else."""
    claim = claims.take_answer(claim_id)
    return Work(
        f"Claim {claim_id}",
        lambda: claims.work(claim, None),
        keep=lambda: api.keep_claim(claim_id),
    )
