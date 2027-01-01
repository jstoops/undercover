"""A payout that waits for a handler: the pause, and how the work ends after it."""

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver

from agent import api
from agent.tests.stubs import (
    StandInStore,
    calls,
    claim_agent,
    decision,
    reach,
    script,
    work_claim,
)
from backend import agent_service

CLAIM = "CLM-1003"


def approve(payout=3750):
    return script(calls("record_decision", decision("approve", payout), "1"))


def sign_off(backend, claim_id=CLAIM):
    return backend.post(f"/api/claims/{claim_id}/sign-off")


def interrupts(claims, claim_id=CLAIM):
    """What a claim's thread waits for an answer to."""
    thread = claims.open_thread(api.get_claim(claim_id), None)
    return thread.graph.get_state(thread.config).interrupts


def raise_limit(backend, limit):
    values = backend.get("/api/settings").json()["values"]
    backend.put("/api/settings", json=values | {"approval_limit": limit})


def test_an_approval_over_the_limit_pauses(backend):
    claims = claim_agent(approve())
    line = work_claim(CLAIM, claims)
    assert line == "CLM-1003: approve $3,750.00, waiting for sign-off"
    [waits] = interrupts(claims)
    assert waits.value == {"claim_id": CLAIM, "payout": 3750}
    assert api.get_claim(CLAIM)["status"] == "waiting_for_sign_off"


def test_a_payment_the_gateway_refuses_pauses(gateway, backend):
    raise_limit(backend, 5000)
    claims = claim_agent(approve())
    work_claim(CLAIM, claims)
    assert api.get_claim(CLAIM)["decision"]["held_for"] == "gateway"
    assert len(interrupts(claims)) == 1


def test_a_limit_that_falls_before_the_payment_pauses(backend, monkeypatch):
    real_pay = api.pay_claim

    def pay_claim(claim_id, amount):
        raise_limit(backend, 100)
        return real_pay(claim_id, amount)

    monkeypatch.setattr(api, "pay_claim", pay_claim)
    claims = claim_agent(approve(420))
    work_claim("CLM-1001", claims)
    assert len(interrupts(claims, "CLM-1001")) == 1


def test_an_evaluations_copy_never_pauses(backend):
    asked = {"agents": 5, "claim_set": "evaluation", "tiny": True}
    run = backend.post("/api/evaluations", json=asked).json()
    saver, copy = InMemorySaver(), run["claims"][0]["claim_id"]
    claims = claim_agent(approve(), saver)
    assert claims.run_claim(copy, run) is False
    assert api.get_claim(copy)["status"] == "waiting_for_sign_off"
    assert not list(saver.list(None))


def test_a_sign_off_ends_the_work_in_another_process(backend, monkeypatch, capsys):
    saver, store = InMemorySaver(), StandInStore()
    work_claim(CLAIM, claim_agent(approve(), saver, store=store))
    assert store.saved == []
    idle = script()
    claims = claim_agent(idle, saver, store=store)
    reach(claims, monkeypatch)
    signed = sign_off(backend).json()
    assert (signed["status"], signed["payment"]["amount"]) == ("decided", 3750)
    assert "CLM-1003: approve $3,750.00, paid" in capsys.readouterr().out
    assert interrupts(claims) == ()
    assert len(store.saved) == 2  # The claim and its decision, once.
    assert (idle.seen, idle.checked) == ([], [])
    steps = backend.get(f"/api/claims/{CLAIM}/steps").json()
    assert "pay_claim" not in [step["name"] for step in steps]
    assert steps[-1]["kind"] == "memory_save"


def test_a_claim_that_isnt_paused_is_refused(backend):
    claims = claim_agent(script(calls("record_decision", decision("decline", 0), "1")))
    with pytest.raises(api.Refused, match="CLM-1003 isn't paused"):
        claims.take_answer(CLAIM)
    work_claim(CLAIM, claims)
    with pytest.raises(api.Refused, match="CLM-1003 isn't paused"):
        claims.take_answer(CLAIM)


def test_a_claim_with_no_answer_yet_is_refused(backend):
    claims = claim_agent(approve())
    work_claim(CLAIM, claims)
    with pytest.raises(api.Refused, match="No handler has answered on claim CLM-1003"):
        claims.take_answer(CLAIM)
    assert len(interrupts(claims)) == 1


def away(request):
    raise httpx.ConnectError("Nobody is listening")


def slow(request):
    raise httpx.ReadTimeout("Nobody answered in time")


def broken(request):
    return httpx.Response(500)


@pytest.mark.parametrize("answer", [away, slow, broken])
def test_a_sign_off_stands_whatever_happens_to_the_agent(
    backend, monkeypatch, caplog, answer
):
    work_claim(CLAIM, claim_agent(approve()))
    stub = httpx.Client(transport=httpx.MockTransport(answer))
    monkeypatch.setattr(agent_service, "client", stub)
    signed = sign_off(backend)
    assert signed.status_code == 200
    assert signed.json()["payment"]["amount"] == 3750
    [warning] = [r for r in caplog.records if r.name == "backend.agent_service"]
    assert "The agent didn't resume CLM-1003" in warning.getMessage()


def test_a_sign_off_stands_when_the_agent_refuses(backend, monkeypatch, caplog):
    reach(claim_agent(script()), monkeypatch)  # It has no thread for this claim.
    work_claim(CLAIM, claim_agent(approve()))
    assert sign_off(backend).json()["status"] == "decided"
    [warning] = [r for r in caplog.records if r.name == "backend.agent_service"]
    assert "isn't paused" in warning.getMessage()
