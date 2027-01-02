"""The UnderCover backend's API: every call the agent makes, and where it goes."""

import os
from typing import Any, Literal

import httpx
from tenacity import (
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

LAPTOP = "http://127.0.0.1:8000"
TIMEOUT = 30
KEY = "UNDERCOVER_API_KEY"

DecisionKind = Literal["approve", "decline", "refer"]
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
Json = dict[str, Any]

# The agent may start before the backend, so a refused connection is tried again.
# The backend closes an idle connection after 5 seconds, so we let go of it first.
client = httpx.Client(
    timeout=TIMEOUT,
    transport=httpx.HTTPTransport(retries=3, limits=httpx.Limits(keepalive_expiry=2)),
)


class Refused(Exception):
    """The app refused a request and said why, such as a claim already decided."""

    by = "app"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail

    def as_shown(self) -> Json:
        """Return the refusal as the model and the claim's page read it."""
        return {"detail": self.detail, "refused_by": self.by}


class ContextRefused(Refused):
    """The context layer refused a lookup, such as a section that doesn't exist."""

    by = "context"


class MemoryRefused(Refused):
    """The memory of a claim's customer couldn't be searched."""

    by = "memory"


class GatewayRefused(Refused):
    """The Gateway's Policy refused a call, which never reached the app."""

    by = "gateway"


class Busy(Exception):
    """AWS had no room for a call, which never ran, so it is safe to ask again."""


# Lambda answers 429 when our account has too many calls going at once. The waits are
# random, so claim agents turned away together don't all come back together. They come
# to 15 seconds at most, since the app waits for its answer while we take its work.
ask_again = Retrying(
    retry=retry_if_exception_type(Busy),
    wait=wait_random_exponential(multiplier=0.5),
    stop=stop_after_attempt(6),
    reraise=True,
)


class MissingKey(Exception):
    """The agent has no key, so the app would refuse everything it asks."""


def is_refusal(status: int) -> bool:
    """Say whether an answer is a refusal. A wrong key is an error in our setup."""
    return httpx.codes.is_client_error(status) and status != httpx.codes.UNAUTHORIZED


def refusal_text(answer: Json) -> str:
    """Return why the app refused, with its list of wrong inputs as one sentence."""
    if "detail" not in answer:
        raise RuntimeError(f"The refusal isn't the app's own: {answer}")
    detail = answer["detail"]
    if isinstance(detail, str):
        return detail
    said = []
    for wrong in detail:
        # Where it is starts with "body", and a check of the whole body has no field.
        field = ".".join(str(part) for part in wrong["loc"][1:])
        message = wrong["msg"].removeprefix("Value error, ")
        said.append(f"{field}: {message}" if field else message)
    return "; ".join(said)


def address() -> str:
    """Return the API's address: at UNDERCOVER_API, or the backend on the laptop."""
    return f"{os.getenv('UNDERCOVER_API') or LAPTOP}/api"


def key() -> str:
    """Return the agent's key, which the app has too."""
    if not (value := os.getenv(KEY)):
        raise MissingKey(f"{KEY} is missing. Add it to .env, then start again")
    return value


@ask_again.wraps
def call(method: str, path: str, body: Json | None = None) -> Any:
    """Call the backend and return its reply, or raise Refused when it says no.

    The address and the key are read for each request, since .env may load after this
    module. A wrong key stops the work rather than being a refusal. A call that AWS
    has no room for is made again, and raises Busy when there is still none.
    """
    headers = {"X-API-Key": key()}
    response = client.request(method, address() + path, json=body, headers=headers)
    if response.status_code == httpx.codes.TOO_MANY_REQUESTS:
        raise Busy(f"AWS had no room for {method} {path}")
    if is_refusal(response.status_code):
        raise Refused(refusal_text(response.json()))
    return response.raise_for_status().json()


def get_claim(claim_id: str) -> Json:
    """A claim in full, with its decision, sign-off and payment."""
    return call("GET", f"/claims/{claim_id}")


def get_policy(policy_id: str) -> Json:
    """A policy: its plan, add-ons, purchase date, trip and travelers."""
    return call("GET", f"/policies/{policy_id}")


def calculate_payout(
    claim_id: str, benefit: Benefit, lines: list[Json], paid_by_others: float
) -> Json:
    """The payout on an approved claim, with the calculation behind it."""
    claimed = {"benefit": benefit, "lines": lines, "paid_by_others": paid_by_others}
    return call("POST", f"/claims/{claim_id}/payout", claimed)


def get_claim_history(customer_id: str) -> list[Json]:
    """A customer's earlier claims."""
    return call("GET", f"/customers/{customer_id}/claims")


def get_configuration() -> Json:
    """The claim agent's current version: its instructions, model and effort."""
    return call("GET", "/configuration")


def get_version(version: int) -> Json:
    """One version of the claim agent: its instructions, model and effort."""
    return call("GET", f"/versions/{version}")


def get_screening() -> Json:
    """The security check's instructions, model and effort."""
    return call("GET", "/screening")


def start_claim(claim_id: str, thread_id: str) -> Json:
    """Mark a waiting claim as in progress, on the thread that holds this try."""
    return call("POST", f"/claims/{claim_id}/start", {"thread_id": thread_id})


def step(thread_id: str, kind: str, name: str, content: str) -> Json:
    """One step the agent took, as the backend records it."""
    return {"thread_id": thread_id, "kind": kind, "name": name, "content": content}


def add_step(claim_id: str, step: Json) -> None:
    """Record one step the agent took on a claim."""
    call("POST", f"/claims/{claim_id}/steps", step)


def start_work(claim_id: str, run_id: int | None) -> int:
    """Start a stretch of work on a claim, in a run or none, and return its id."""
    return call("POST", f"/claims/{claim_id}/work", {"run_id": run_id})["work_id"]


def add_model_call(
    work_id: int, tokens_in: int, tokens_out: int, cost: float, steps: list[Json]
) -> None:
    """Record a model call's tokens and cost, with the steps of its reply."""
    used = {"tokens_in": tokens_in, "tokens_out": tokens_out, "cost": cost}
    call("POST", f"/work/{work_id}/model-calls", {**used, "steps": steps})


def finish_work(work_id: int) -> None:
    """End a stretch of work on a claim."""
    call("POST", f"/work/{work_id}/finish")


def take_claim(claim_id: str, resumes: bool) -> Json:
    """Take a claim a handler sent back, which only the first to ask can do."""
    return call("POST", f"/claims/{claim_id}/take", {"resumes": resumes})


def keep_claim(claim_id: str) -> None:
    """Say that the agent is still working on a claim it resumed."""
    call("POST", f"/claims/{claim_id}/heard")


def fail_claim(claim_id: str, thread_id: str, reason: str) -> Json:
    """Record that the agent failed on a claim, which goes back in the queue."""
    failure = {"thread_id": thread_id, "reason": reason}
    return call("POST", f"/claims/{claim_id}/failure", failure)


def record_decision(claim_id: str, **record: str | float) -> Json:
    """Record a decision on a claim: its payout, reason, section and who made it."""
    return call("POST", f"/claims/{claim_id}/decision", record)


def pay_claim(claim_id: str, amount: float) -> Json:
    """Pay a claim's approved payout."""
    return call("POST", f"/claims/{claim_id}/payment", {"amount": amount})


def hold_payment(claim_id: str) -> Json:
    """Have a handler sign off an approved payment that the Gateway refused."""
    return call("POST", f"/claims/{claim_id}/hold")


def get_run(run_id: int) -> Json:
    """A run with its claims, in the order to work them."""
    return call("GET", f"/runs/{run_id}")


def finish_run(run: Json) -> None:
    """Record that a run worked all its claims. The backend grades an evaluation."""
    part = "evaluations" if run["kind"] == "evaluation" else "runs"
    call("POST", f"/{part}/{run['run_id']}/finish")


def keep_run(run_id: int) -> None:
    """Say that the agent is still working on a run."""
    call("POST", f"/runs/{run_id}/heard")


def fail_run(run_id: int, why: str) -> None:
    """Mark a run whose work broke off as stopped, and say why."""
    call("POST", f"/runs/{run_id}/failure", {"why": why})
