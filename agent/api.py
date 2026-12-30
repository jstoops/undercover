"""The UnderCover backend's API: every call the agent makes, and where it goes."""

import os
from typing import Any, Literal
from urllib.parse import urlencode

import httpx

BASE_URL = "http://127.0.0.1:8000/api"
TIMEOUT = 30
KEY = "UNDERCOVER_API_KEY"

Document = Literal["policy_wording", "claims_manual"]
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

# The service may start before the backend, so a refused connection is tried again.
# The backend closes an idle connection after 5 seconds, so we let go of it first.
client = httpx.Client(
    base_url=BASE_URL,
    timeout=TIMEOUT,
    transport=httpx.HTTPTransport(retries=3, limits=httpx.Limits(keepalive_expiry=2)),
)


class Refused(Exception):
    """The backend refused a request and said why, such as a claim already decided."""

    def __init__(self, detail: Any) -> None:
        super().__init__(detail)
        self.detail = detail


def call(method: str, path: str, body: Json | None = None) -> Any:
    """Call the backend and return its reply, or raise Refused when it says no.

    The key is read for each request, since .env may load after this module. A wrong
    one is an error in our setup, so it stops the work rather than being a refusal.
    """
    headers = {"X-API-Key": os.environ[KEY]}
    response = client.request(method, path, json=body, headers=headers)
    if response.is_client_error and response.status_code != httpx.codes.UNAUTHORIZED:
        raise Refused(response.json()["detail"])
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


def search_documents(query: str) -> list[Json]:
    """The sections of the wording and the manual that mention a word or phrase."""
    return call("GET", f"/documents/search?{urlencode({'query': query})}")


def read_section(document: Document, number: int) -> Json:
    """One section of the policy wording or the claims manual."""
    return call("GET", f"/documents/{document}/sections/{number}")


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


def fail_claim(claim_id: str, thread_id: str, reason: str) -> Json:
    """Record that the agent failed on a claim, which goes back in the queue."""
    failure = {"thread_id": thread_id, "reason": reason}
    return call("POST", f"/claims/{claim_id}/failure", failure)


def record_decision(
    claim_id: str,
    decision: DecisionKind,
    payout: float,
    reason: str,
    section: str,
) -> Json:
    """Record the decision on a claim in progress."""
    return call(
        "POST",
        f"/claims/{claim_id}/decision",
        {
            "decision": decision,
            "payout": payout,
            "reason": reason,
            "section": section,
        },
    )


def pay_claim(claim_id: str, amount: float) -> Json:
    """Pay a claim's approved payout."""
    return call("POST", f"/claims/{claim_id}/payment", {"amount": amount})


def start_dispatch(agents: int) -> Json:
    """Start a dispatch of the queue, and return it with the claims it works."""
    return call("POST", "/dispatches", {"agents": agents})


def start_evaluation(agents: int, claim_set: str, tiny: bool) -> Json:
    """Start an evaluation, and return it with the copies it works."""
    chosen = {"agents": agents, "claim_set": claim_set, "tiny": tiny}
    return call("POST", "/evaluations", chosen)


def get_run(run_id: int) -> Json:
    """A run with its claims, in the order to work them."""
    return call("GET", f"/runs/{run_id}")


def finish_run(run: Json) -> None:
    """Record that a run worked all its claims. The backend grades an evaluation."""
    part = "evaluations" if run["kind"] == "evaluation" else "runs"
    call("POST", f"/{part}/{run['run_id']}/finish")


def stop_runs(why: str) -> None:
    """Mark any run still running as stopped, and say why."""
    call("POST", "/runs/stop", {"why": why})
