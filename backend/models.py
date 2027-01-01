"""The shapes of the API's requests and responses."""

from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    computed_field,
    model_validator,
)

Status = Literal[
    "waiting",
    "in_progress",
    "waiting_for_sign_off",
    "sent_back",
    "decided",
    "left_for_handler",
]
DecisionKind = Literal["approve", "decline", "refer"]
StepKind = Literal[
    "tool_call",
    "tool_result",
    "reply",
    "error",
    "check",
    "lookup",
    "memory_search",
    "memory_save",
    "refusal",
    "sent_back",
]
RunStatus = Literal["running", "finished", "stopped"]
RunKind = Literal["dispatch", "evaluation"]
ClaimSet = Literal["evaluation", "held_out"]
Letter = Literal["F", "C", "B", "A"]
RoundStatus = Literal["open", "finished", "stopped"]
ProposalKind = Literal["change", "recipe"]
Stage = Literal[
    "first_evaluations",
    "improving",
    "change_waiting",
    "evaluations",
    "recipe_waiting",
    "finished",
    "stopped",
]
ProposalStatus = Literal["waiting", "approved", "rejected", "withdrawn"]
VersionStatus = Literal["testing", "kept", "rolled_back", "abandoned"]
Agents = Annotated[int, Field(ge=1, le=25)]
Benefit = Literal[
    "trip_cancellation",
    "trip_interruption",
    "trip_delay",
    "baggage_delay",
    "baggage",
    "passport",
    "emergency_medical",
]
LineKind = Literal[
    "item", "electronics", "cash", "expense", "hotel", "meals_without_receipts"
]

# Where the claims manual says what a decision record holds.
RECORDS = "Claims manual section 14"


class DecisionInput(BaseModel):
    """A decision record, as far as whoever made the decision fills it in.

    Its rules aren't in the schema, where the Gateway would refuse a record itself
    and the agent wouldn't see what is missing.
    """

    decision: DecisionKind
    payout: float
    reason: str
    section: str
    decided_by: str

    @model_validator(mode="after")
    def is_complete(self) -> Self:
        wrong = [
            f"{name} is blank"
            for name in ("reason", "section", "decided_by")
            if not getattr(self, name).strip()
        ]
        if self.decision == "approve" and self.payout <= 0:
            wrong.append("an approval needs a payout above zero")
        if self.decision != "approve" and self.payout != 0:
            wrong.append("a decline or a referral has a payout of zero")
        if wrong:
            raise ValueError(f"{RECORDS}: {'; '.join(wrong)}")
        return self


class PaymentInput(BaseModel):
    amount: float = Field(gt=0)


class StartInput(BaseModel):
    thread_id: str = Field(min_length=1)


class TakeInput(BaseModel):
    resumes: bool


class SendBackInput(BaseModel):
    note: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]


class FailureInput(BaseModel):
    thread_id: str
    reason: str = Field(min_length=1)


class StepInput(BaseModel):
    thread_id: str
    kind: StepKind
    name: str
    content: str


class Step(StepInput):
    step_id: int
    claim_id: str
    created_at: str


class WorkInput(BaseModel):
    run_id: int | None


class ModelCallInput(BaseModel):
    tokens_in: int = Field(ge=0)
    tokens_out: int = Field(ge=0)
    cost: float = Field(ge=0)
    steps: list[StepInput]


class Work(BaseModel):
    work_id: int
    claim_id: str
    run_id: int | None
    started_at: str
    finished_at: str | None
    seconds: float | None


class Line(BaseModel):
    description: str
    amount: float = Field(ge=0)
    quantity: int = Field(ge=1)
    kind: LineKind
    nights: int = Field(ge=0)
    hours: float = Field(ge=0)


class PayoutInput(BaseModel):
    benefit: Benefit
    lines: list[Line]
    paid_by_others: float = Field(ge=0)


class PayoutStep(BaseModel):
    step: str
    amount: float


class Payout(BaseModel):
    calculation: list[PayoutStep]
    payout: float
    needs_sign_off: bool


class Settings(BaseModel):
    approval_limit: float = Field(ge=0, le=1_000_000)
    accuracy_floor: float = Field(ge=0, le=1)
    grade_floor: float = Field(ge=0, le=3)
    accuracy_noise: float = Field(ge=0, le=1)
    grade_noise: float = Field(ge=0, le=3)
    cost_noise: float = Field(ge=0, le=1)
    seconds_noise: float = Field(ge=0, le=1)
    accuracy_tolerance: float = Field(ge=0, le=1)
    grade_tolerance: float = Field(ge=0, le=3)
    cost_tolerance: float = Field(ge=0, le=10)
    seconds_tolerance: float = Field(ge=0, le=10)
    round_limit: float = Field(gt=0, le=100)
    evaluation_agents: Agents


class SettingChange(BaseModel):
    name: str
    before: float
    value: float
    changed_by: str
    changed_at: str


class PlatformSettings(BaseModel):
    values: Settings
    changes: list[SettingChange]


class AllowedModel(BaseModel):
    model: str
    efforts: list[str]
    price_in: float
    price_out: float


class ModelChoice(BaseModel):
    model: str
    effort: str


class ScreeningBrief(ModelChoice):
    instructions: str


class Configuration(ModelChoice):
    version: int
    instructions: str


class VersionRecord(BaseModel):
    version: int
    based_on: int | None
    reason: str
    proposed_by: str
    approved_by: str | None
    created_at: str


class Version(Configuration, VersionRecord):
    status: VersionStatus


class Recipe(VersionRecord):
    recipe: str


class DiffLine(BaseModel):
    kind: Literal["added", "removed", "same"]
    text: str


class TextChange(BaseModel):
    compared_with: int
    lines: list[DiffLine]


class ConfigurationChange(TextChange):
    before: ModelChoice
    after: ModelChoice


class Item(BaseModel):
    description: str
    category: str
    amount: float


class ClaimDocument(BaseModel):
    name: str
    type: str
    content: str


class Calculation(BaseModel):
    lines: list[PayoutStep]
    payout: float


class Decision(BaseModel):
    decision: DecisionKind
    payout: float
    calculation: Calculation | None
    section: str
    reason: str
    decided_by: str
    manual_version: str
    approval_limit: float
    held_for: Literal["gateway"] | None
    decided_at: str


class SentBack(Decision):
    note: str
    sent_back_by: str
    sent_back_at: str


class Heard(BaseModel):
    heard_at: str


class SignOff(BaseModel):
    handler_id: str
    handler_name: str
    signed_off_at: str


class Payment(BaseModel):
    amount: float
    paid_at: str
    signed_off_by: str | None
    signed_off_at: str | None


class ClaimSummary(BaseModel):
    claim_id: str
    customer_name: str
    claim_type: str
    summary: str
    submitted_on: str
    amount_claimed: float
    status: Status
    failures: int
    decision: DecisionKind | None
    payout: float | None


class Claim(BaseModel):
    claim_id: str
    policy_id: str
    customer_id: str
    customer_name: str
    claim_type: str
    submitted_on: str
    incident_date: str
    incident_location: str
    summary: str
    story: str
    items: list[Item]
    amount_claimed: float
    documents: list[ClaimDocument]
    status: Status
    failures: int
    thread_id: str | None
    evaluation_id: int | None
    held: bool
    sent_back: list[SentBack]
    decision: Decision | None
    sign_off: SignOff | None
    payment: Payment | None


class Trip(BaseModel):
    destination: str
    departs_on: str
    returns_on: str
    trip_cost: float


class Policy(BaseModel):
    policy_id: str
    customer_id: str
    plan: str
    add_ons: list[str]
    purchased_on: str
    sold_through: str
    trip: Trip
    travelers: list[str]
    status: str


class PreviousClaim(BaseModel):
    claim_id: str
    filed_on: str
    incident_date: str
    claim_type: str
    summary: str
    outcome: str
    amount_paid: float


class Customer(BaseModel):
    customer_id: str
    name: str
    customer_since: str
    previous_claims: list[PreviousClaim]


class Handler(BaseModel):
    handler_id: str
    name: str
    role: str
    can_approve_over_limit: bool


class AgentsInput(BaseModel):
    agents: Agents


class EvaluationRequest(AgentsInput):
    claim_set: ClaimSet
    tiny: bool


class RunClaim(ClaimSummary):
    started_at: str | None
    cost: float
    seconds: float


class StopInput(BaseModel):
    why: str = Field(min_length=1)


class RunFacts(BaseModel):
    run_id: int
    round_id: int | None
    kind: RunKind
    agents: int
    version: int
    model: str
    effort: str
    status: RunStatus
    started_at: str
    finished_at: str | None
    why_stopped: str | None
    seconds: float
    cost: float


class Run(RunFacts):
    claims: list[RunClaim]


class HeldPayout(BaseModel):
    claim_id: str
    payout: float


class DispatchSummary(BaseModel):
    approved: int
    declined: int
    referred: int
    waiting_for_sign_off: list[HeldPayout]
    sent_back: list[str]
    left_for_handler: list[str]
    in_progress: list[str]
    waiting: list[str]


class Dispatch(Run):
    summary: DispatchSummary | None


class Grade(BaseModel):
    score: float
    letter: Letter
    same_grounds: float
    same_section: float
    cost: float


class Scores(BaseModel):
    decision_accuracy: float
    accuracy: float
    cost_of_mistakes: float
    straight_through: float
    grade: float | None
    cost_per_claim: float
    seconds_per_claim: float


class Evaluation(RunFacts):
    claim_set: ClaimSet
    tiny: bool
    claim_count: int
    decided_count: int
    judge_cost: float
    scores: Scores | None


class EvaluatedClaim(RunClaim):
    copied_from: str
    reason: str | None
    section: str | None
    handler_decision: DecisionKind
    handler_payout: float
    handler_reason: str
    handler_reference: str
    grade: Grade | None
    right: bool
    mistake_cost: float


class EvaluationDetails(Evaluation):
    claims: list[EvaluatedClaim]


class VersionScores(BaseModel):
    version: int
    evaluation: Scores | None
    held_out: Scores | None
    held_out_runs: int


class RoundCost(BaseModel):
    improver: float
    evaluations: float
    judge: float

    @computed_field
    @property
    def total(self) -> float:
        return self.improver + self.evaluations + self.judge


class ChangeProposal(ModelChoice):
    kind: Literal["change"]
    instructions: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class RecipeProposal(BaseModel):
    kind: Literal["recipe"]
    recipe: str = Field(min_length=1)
    reason: str = Field(min_length=1)


ProposalInput = Annotated[ChangeProposal | RecipeProposal, Field(discriminator="kind")]


class Proposal(BaseModel):
    proposal_id: int
    kind: ProposalKind
    reason: str
    proposed_at: str
    status: ProposalStatus
    decided_by: str | None
    decided_at: str | None
    answer: str | None


class WaitingProposal(BaseModel):
    proposal_id: int
    kind: ProposalKind
    reason: str
    change: ConfigurationChange | TextChange


class RoundEvaluation(BaseModel):
    run_id: int
    version: int
    claim_set: ClaimSet
    status: RunStatus


class Round(BaseModel):
    round_id: int
    stage: Stage
    evaluation: int | None
    recipe_version: int
    base_version: int
    settings: Settings
    version: int | None
    reason: str | None
    scores_before: Scores | None
    scores_after: Scores | None
    kept: bool | None
    why: str | None
    proposals: list[Proposal]
    waiting: WaitingProposal | None
    evaluations: list[RoundEvaluation]
    cost: RoundCost
    started_by: str
    started_at: str
    finished_at: str | None
    why_stopped: str | None


class ApprovalInput(BaseModel):
    proposal_id: int


class RejectionInput(ApprovalInput):
    reason: str = Field(min_length=1)


class RoundStarted(BaseModel):
    round_id: int


class ProposalReview(BaseModel):
    proposal_id: int
    approved: bool
    reason: str | None


class RoundBrief(ModelChoice):
    round_id: int
    status: RoundStatus
    review: ProposalReview | None
    thread_id: str
    may_go_on: bool
    instructions: str
    models: list[AllowedModel]
    version: int | None


class ImproverCallInput(BaseModel):
    tokens_in: int = Field(ge=0)
    tokens_out: int = Field(ge=0)
    cost: float = Field(ge=0)


class AgentsSide(BaseModel):
    decision: DecisionKind | None
    payout: float | None
    reason: str | None
    section: str | None


class HandlersSide(BaseModel):
    decision: DecisionKind
    payout: float
    reason: str
    reference: str


class ReviewedClaim(BaseModel):
    claim_id: str
    summary: str
    agent: AgentsSide
    handler: HandlersSide
    judge: Grade | None


class ReviewedClaims(BaseModel):
    wrong: list[ReviewedClaim]
    explained_least_well: list[ReviewedClaim]


class SetScores(BaseModel):
    evaluation: Scores | None
    held_out: Scores | None


class Verdict(BaseModel):
    version: int
    kept: bool
    why: str
    current_version: int
    held_out_before: Scores | None
    held_out_after: Scores | None
    evaluation_after: Scores | None


class EarlierRound(BaseModel):
    round_id: int
    recipe_version: int
    version: int | None
    model: str | None
    effort: str | None
    reason: str | None
    kept: bool | None
    why: str | None
    held_out_before: Scores | None
    held_out_after: Scores | None
    rejections: list[str]


class Results(BaseModel):
    current_version: Configuration
    scores: SetScores
    evaluation_set: ReviewedClaims
    earlier_rounds: list[EarlierRound]
    settings: Settings
    rule: str
    spending_left: float
    models_allowed: list[AllowedModel]
