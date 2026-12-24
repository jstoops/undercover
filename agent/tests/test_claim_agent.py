import json

import httpx
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, SystemMessage

from agent import api, harness, tools
from agent.tests.stubs import REASON, calls, decision, script
from backend import models

PROVIDER_ERROR = RuntimeError("The model provider is busy")


def work(claim_id, model, callbacks=()):
    return harness.work_claim(claim_id, model, list(callbacks))


def steps(backend, claim_id):
    return backend.get(f"/api/claims/{claim_id}/steps").json()


def claim(backend, claim_id):
    return backend.get(f"/api/claims/{claim_id}").json()


def approve_and_pay(claim_id="CLM-1001", payout=420, **kwargs):
    return script(
        calls("decide_claim", decision(claim_id, "approve", payout), "1"),
        calls("pay_claim", {"claim_id": claim_id, "amount": payout}, "2"),
        AIMessage(content="Approved and paid."),
        **kwargs,
    )


def test_approves_and_pays(backend):
    model = script(
        AIMessage(
            content="I will read the claim first.",
            tool_calls=[
                {"name": "get_claim", "args": {"claim_id": "CLM-1001"}, "id": "1"}
            ],
        ),
        calls("get_policy", {"policy_id": "POL-2001"}, "2"),
        calls("get_customer", {"customer_id": "CUS-3001"}, "3"),
        calls("decide_claim", decision("CLM-1001", "approve", 420), "4"),
        calls("pay_claim", {"claim_id": "CLM-1001", "amount": 420}, "5"),
        AIMessage(content="Approved $420.00 and paid."),
    )
    line = work("CLM-1001", model)
    assert line == "CLM-1001: approve $420.00, paid"
    record = claim(backend, "CLM-1001")
    assert record["status"] == "decided"
    assert record["decision"]["reason"] == REASON
    assert record["payment"]["amount"] == 420
    recorded = steps(backend, "CLM-1001")
    assert [(s["kind"], s["name"]) for s in recorded] == [
        ("reply", ""),
        ("tool_call", "get_claim"),
        ("tool_result", "get_claim"),
        ("tool_call", "get_policy"),
        ("tool_result", "get_policy"),
        ("tool_call", "get_customer"),
        ("tool_result", "get_customer"),
        ("tool_call", "decide_claim"),
        ("tool_result", "decide_claim"),
        ("tool_call", "pay_claim"),
        ("tool_result", "pay_claim"),
        ("reply", ""),
    ]
    assert len({s["thread_id"] for s in recorded}) == 1
    assert json.loads(recorded[1]["content"]) == {"claim_id": "CLM-1001"}
    assert "Rome" in recorded[2]["content"]
    assert recorded[-1]["content"] == "Approved $420.00 and paid."


def test_the_system_prompt_is_the_instructions_alone(backend):
    model = approve_and_pay()
    work("CLM-1001", model)
    system = model.seen[0][0]
    assert isinstance(system, SystemMessage)
    assert system.text == backend.get("/api/instructions").json()["claim"]
    assert "## 10. How we work out your payment" not in system.text
    assert model.seen[0][1].text == "Please decide CLM-1001."


def test_a_refusal_goes_back_to_the_model(backend):
    model = approve_and_pay("CLM-1003", 3750)
    line = work("CLM-1003", model)
    assert line == "CLM-1003: approve $3,750.00, waiting for sign-off"
    record = claim(backend, "CLM-1003")
    assert record["status"] == "awaiting_sign_off"
    assert record["payment"] is None
    paid = steps(backend, "CLM-1003")[-2]
    assert (paid["kind"], paid["name"]) == ("tool_result", "pay_claim")
    detail = json.loads(paid["content"])["detail"]
    assert "held until a handler signs off" in detail
    assert detail in model.seen[-1][-1].text


def test_declines(backend):
    model = script(
        calls("decide_claim", decision("CLM-1004", "decline", 0), "1"),
        AIMessage(content="Declined."),
    )
    assert work("CLM-1004", model) == "CLM-1004: decline"
    assert claim(backend, "CLM-1004")["payment"] is None


def test_a_decided_claim_has_nothing_to_do(backend):
    refer = calls("decide_claim", decision("CLM-1004", "refer", 0), "1")
    work("CLM-1004", script(refer, AIMessage(content="Referred.")))
    before = steps(backend, "CLM-1004")
    line = work("CLM-1004", script(AIMessage(content="Again.")))
    assert line == "Claim CLM-1004 is decided, so there is nothing to do"
    assert steps(backend, "CLM-1004") == before


def test_a_provider_error_is_tried_again(backend):
    model = approve_and_pay(errors=[PROVIDER_ERROR])
    line = work("CLM-1001", model)
    assert line == "CLM-1001: approve $420.00, paid"
    assert claim(backend, "CLM-1001")["failures"] == 0


def test_a_claim_that_keeps_failing_is_left_for_a_handler(backend):
    errors = [PROVIDER_ERROR] * (harness.MODEL_RETRIES + 1)
    first = work("CLM-1001", script(errors=errors))
    assert first == (
        "CLM-1001: failed (RuntimeError: The model provider is busy),"
        " back in the queue for another try"
    )
    record = claim(backend, "CLM-1001")
    assert record["status"] == "waiting"
    assert record["failures"] == 1
    second = work("CLM-1001", script(errors=errors))
    assert second == (
        "CLM-1001: failed again (RuntimeError: The model provider is busy),"
        " left for a handler"
    )
    assert claim(backend, "CLM-1001")["status"] == "left_for_handler"
    failures = [s for s in steps(backend, "CLM-1001") if s["kind"] == "error"]
    assert [s["content"] for s in failures] == [
        "RuntimeError: The model provider is busy"
    ] * 2
    assert failures[0]["thread_id"] != failures[1]["thread_id"]


def test_finishing_without_a_decision_is_a_failure(backend):
    line = work("CLM-1001", script(AIMessage(content="Not sure.")))
    assert line == (
        "CLM-1001: failed (the agent finished without recording a decision),"
        " back in the queue for another try"
    )
    assert claim(backend, "CLM-1001")["status"] == "waiting"


def test_too_many_model_calls_is_a_failure(backend, monkeypatch):
    monkeypatch.setattr(harness, "MODEL_CALL_LIMIT", 2)
    model = script(
        calls("get_claim", {"claim_id": "CLM-1001"}, "1"),
        calls("get_claim", {"claim_id": "CLM-1001"}, "2"),
        calls("get_claim", {"claim_id": "CLM-1001"}, "3"),
    )
    line = work("CLM-1001", model)
    assert line.startswith("CLM-1001: failed (ModelCallLimitExceededError")
    assert claim(backend, "CLM-1001")["failures"] == 1


def test_a_backend_call_that_times_out_is_tried_again(backend, monkeypatch):
    real_call = api.call
    timeouts = [httpx.ReadTimeout("timed out")]

    def call(method, path, body=None):
        if (method, path) == ("GET", "/claims/CLM-1001") and timeouts:
            raise timeouts.pop()
        return real_call(method, path, body)

    monkeypatch.setattr(api, "call", call)
    model = script(
        calls("get_claim", {"claim_id": "CLM-1001"}, "0"),
        *approve_and_pay().messages,
    )
    line = work("CLM-1001", model)
    assert line == "CLM-1001: approve $420.00, paid"
    results = [s for s in steps(backend, "CLM-1001") if s["name"] == "get_claim"]
    assert "Rome" in results[1]["content"]


def test_an_error_after_the_decision_leaves_it_as_it_is(backend, monkeypatch):
    real_call = api.call

    def call(method, path, body=None):
        if path.endswith("/payment"):
            raise httpx.ConnectError("The backend went away")
        return real_call(method, path, body)

    monkeypatch.setattr(api, "call", call)
    line = work("CLM-1001", approve_and_pay())
    assert line == (
        "CLM-1001: approve $420.00, not paid,"
        " after an error: ConnectError: The backend went away"
    )
    record = claim(backend, "CLM-1001")
    assert record["status"] == "decided"
    assert record["decision"]["payout"] == 420
    assert record["payment"] is None
    assert record["failures"] == 0
    decided = [s for s in steps(backend, "CLM-1001") if s["name"] == "decide_claim"]
    assert len(decided) == 2


def test_records_the_sections_it_reads(backend):
    model = script(
        calls("list_sections", {"document": "claims-manual"}, "1"),
        calls("read_section", {"document": "claims-manual", "number": 7}, "2"),
        AIMessage(content="Read the notes."),
    )
    work("CLM-1020", model)
    recorded = steps(backend, "CLM-1020")
    assert [(s["kind"], s["name"]) for s in recorded[:5]] == [
        ("tool_call", "list_sections"),
        ("tool_result", "list_sections"),
        ("tool_call", "read_section"),
        ("tool_result", "read_section"),
        ("reply", ""),
    ]
    assert "Wild animals" in recorded[1]["content"]
    assert json.loads(recorded[2]["content"]) == {
        "document": "claims-manual",
        "number": 7,
    }
    section = json.loads(recorded[3]["content"])
    assert section["title"] == "Interpretation notes"
    assert "Monkeys, gulls, bears" in section["text"]


def test_works_out_the_payout_with_the_tool(backend):
    claimed = {
        "policy_id": "POL-2001",
        "benefit": "trip_delay",
        "lines": [{"description": "Taxi", "amount": 80, "kind": "expense"}],
    }
    model = script(
        calls("calculate_payout", claimed, "1"),
        calls("decide_claim", decision("CLM-1001", "approve", 80), "2"),
        AIMessage(content="Approved."),
    )
    work("CLM-1001", model)
    result = steps(backend, "CLM-1001")[1]
    assert (result["kind"], result["name"]) == ("tool_result", "calculate_payout")
    assert json.loads(result["content"])["payout"] == 80
    assert model.seen[1][-1].text == result["content"]


def test_the_payout_tool_offers_what_the_backend_takes():
    assert api.Benefit == models.Benefit
    assert api.LineKind == models.LineKind
    assert set(tools.Line.model_fields) == set(models.Line.model_fields)


class Trace(BaseCallbackHandler):
    """Stands in for Langfuse: notes the session of each run it is given."""

    def __init__(self):
        self.sessions = set()

    def on_chat_model_start(self, serialized, messages, *, metadata=None, **kwargs):
        self.sessions.add((metadata or {}).get("langfuse_session_id"))


def test_a_claims_work_is_traced_in_one_session(backend):
    trace = Trace()
    work("CLM-1001", approve_and_pay(), [trace])
    thread_id = steps(backend, "CLM-1001")[0]["thread_id"]
    assert trace.sessions == {f"CLM-1001-{thread_id}"}


def test_tracing_is_off_without_langfuse_keys(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    assert harness.tracing() == []
