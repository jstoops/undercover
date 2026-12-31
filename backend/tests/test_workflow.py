import re

import pytest
from sqlalchemy import func, select, update

from backend.db import engine
from backend.tables import payments
from backend.tests.stubs import MARCUS, sign_in


def start(client, claim_id):
    return client.post(f"/api/claims/{claim_id}/start", json={"thread_id": "t1"})


def decide(client, claim_id, decision, payout):
    return client.post(
        f"/api/claims/{claim_id}/decision",
        json={
            "decision": decision,
            "payout": payout,
            "reason": "The wording covers it.",
            "section": "Section 3, Trip Delay",
        },
    )


def pay(client, claim_id, amount):
    return client.post(f"/api/claims/{claim_id}/payment", json={"amount": amount})


def sign_off(client, claim_id):
    return client.post(f"/api/claims/{claim_id}/sign-off")


def approved(client, claim_id, payout):
    start(client, claim_id)
    return decide(client, claim_id, "approve", payout)


def test_the_claim_agents_instructions(client):
    claim = client.get("/api/configuration").json()["instructions"]
    assert claim.startswith("# The UnderCover Agent: working a claim")
    assert "$1,000" in claim
    assert "`search_documents`" in claim
    assert "`read_section`" in claim
    assert "A recorded decision is final" in claim
    assert "evals" not in claim
    assert "handlers' decisions" not in claim


def test_instructions_give_a_goal_not_a_script(client):
    text = client.get("/api/versions").json()[0]["instructions"]
    assert "## Your goal" in text
    assert not re.search(r"^\s*\d+\. ", text, re.MULTILINE)


def test_start_claim(client):
    response = start(client, "CLM-1001")
    assert response.status_code == 200
    assert response.json()["status"] == "in_progress"
    assert response.json()["thread_id"] == "t1"
    again = start(client, "CLM-1001")
    assert again.status_code == 409
    assert again.json()["detail"] == "Claim CLM-1001 is in progress"


def fail(client, claim_id, reason="The model provider timed out"):
    return client.post(
        f"/api/claims/{claim_id}/failure",
        json={"thread_id": "t1", "reason": reason},
    )


def test_a_failed_claim_goes_back_in_the_queue_once(client):
    start(client, "CLM-1001")
    first = fail(client, "CLM-1001")
    assert first.status_code == 200
    assert first.json()["status"] == "waiting"
    assert first.json()["failures"] == 1
    start(client, "CLM-1001")
    second = fail(client, "CLM-1001", "The agent finished without a decision")
    assert second.json()["status"] == "left_for_handler"
    assert second.json()["failures"] == 2
    refused = start(client, "CLM-1001")
    assert refused.status_code == 409
    assert refused.json()["detail"] == "Claim CLM-1001 is left for a handler"
    errors = [
        (s["kind"], s["thread_id"], s["content"])
        for s in client.get("/api/claims/CLM-1001/steps").json()
    ]
    assert errors == [
        ("error", "t1", "The model provider timed out"),
        ("error", "t1", "The agent finished without a decision"),
    ]
    queue = {c["claim_id"]: c for c in client.get("/api/claims").json()}
    assert queue["CLM-1001"]["status"] == "left_for_handler"
    assert queue["CLM-1001"]["failures"] == 2


def test_only_a_claim_in_progress_can_fail(client):
    assert fail(client, "CLM-1001").status_code == 409
    approved(client, "CLM-1002", 420)
    pay(client, "CLM-1002", 420)
    assert fail(client, "CLM-1002").status_code == 409
    claim = client.get("/api/claims/CLM-1002").json()
    assert claim["status"] == "decided"
    assert claim["failures"] == 0
    assert claim["payment"]["amount"] == 420
    assert client.get("/api/claims/CLM-1002/steps").json() == []
    assert fail(client, "CLM-9999").status_code == 404
    start(client, "CLM-1003")
    assert fail(client, "CLM-1003", "").status_code == 422


def test_an_approved_claim_cannot_fail(client):
    before = approved(client, "CLM-1001", 420).json()
    refused = fail(client, "CLM-1001")
    assert refused.status_code == 409
    assert refused.json()["detail"] == "Claim CLM-1001 already has a decision"
    assert client.get("/api/claims/CLM-1001").json() == before


def test_a_decided_claim_is_final(client):
    approved(client, "CLM-1001", 420)
    pay(client, "CLM-1001", 420)
    response = start(client, "CLM-1001")
    assert response.status_code == 409
    assert response.json()["detail"] == "Claim CLM-1001 is decided"


def test_a_repeated_decision_counts_as_done(client):
    first = approved(client, "CLM-1001", 420)
    repeat = decide(client, "CLM-1001", "approve", 420)
    assert repeat.status_code == 200
    assert repeat.json() == first.json()
    pay(client, "CLM-1001", 420)
    assert decide(client, "CLM-1001", "approve", 420).json()["status"] == "decided"
    for kind, payout in [("approve", 400), ("decline", 0)]:
        refused = decide(client, "CLM-1001", kind, payout)
        assert refused.status_code == 409
        assert "already has a decision, approve $420.00" in refused.json()["detail"]
    assert client.get("/api/claims/CLM-1001").json()["decision"]["payout"] == 420


def test_a_repeated_payment_counts_as_done(client):
    approved(client, "CLM-1001", 420)
    first = pay(client, "CLM-1001", 420)
    with engine().begin() as db:
        db.execute(update(payments).values(paid_at="earlier"))
    repeat = pay(client, "CLM-1001", 420)
    assert repeat.status_code == 200
    assert repeat.json()["payment"] == first.json()["payment"] | {"paid_at": "earlier"}
    assert pay(client, "CLM-1001", 400).status_code == 422


def test_steps(client):
    for kind, name in [("tool_call", "get_claim"), ("tool_result", "get_claim")]:
        response = client.post(
            "/api/claims/CLM-1001/steps",
            json={"thread_id": "t1", "kind": kind, "name": name, "content": "{}"},
        )
        assert response.status_code == 200
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert [(s["kind"], s["name"]) for s in steps] == [
        ("tool_call", "get_claim"),
        ("tool_result", "get_claim"),
    ]
    assert steps[0]["thread_id"] == "t1"
    assert steps[0]["created_at"]
    assert client.get("/api/claims/CLM-1002/steps").json() == []


def test_steps_need_a_known_claim_and_kind(client):
    step = {"thread_id": "t1", "kind": "tool_call", "name": "x", "content": ""}
    assert client.post("/api/claims/CLM-9999/steps", json=step).status_code == 404
    assert client.get("/api/claims/CLM-9999/steps").status_code == 404
    bad = {**step, "kind": "thought"}
    assert client.post("/api/claims/CLM-1001/steps", json=bad).status_code == 422


def test_approve_and_pay_up_to_the_limit(client):
    response = approved(client, "CLM-1001", 420)
    assert response.json()["status"] == "in_progress"
    assert response.json()["decision"]["payout"] == 420
    paid = pay(client, "CLM-1001", 420.00)
    assert paid.status_code == 200
    assert paid.json()["payment"]["amount"] == 420
    assert paid.json()["payment"]["paid_at"]
    assert paid.json()["payment"]["signed_off_by"] is None
    assert paid.json()["status"] == "decided"
    queue = {c["claim_id"]: c for c in client.get("/api/claims").json()}
    assert queue["CLM-1001"]["status"] == "decided"
    assert queue["CLM-1001"]["decision"] == "approve"
    assert queue["CLM-1001"]["payout"] == 420


def test_exactly_the_limit_pays_without_sign_off(client):
    assert approved(client, "CLM-1002", 1000).json()["status"] == "in_progress"
    assert pay(client, "CLM-1002", 1000).status_code == 200


OVER_LIMIT = (403, "A payment over $1,000.00 needs a handler's sign-off")


def answer(response):
    return response.status_code, response.json()["detail"]


def set_limit(client, limit):
    values = client.get("/api/settings").json()["values"]
    changed = client.put("/api/settings", json=values | {"approval_limit": limit})
    assert changed.status_code == 200


def payments_made():
    with engine().connect() as db:
        return db.execute(select(func.count()).select_from(payments)).scalar()


def test_payment_over_the_limit_waits_for_sign_off(client):
    assert approved(client, "CLM-1003", 1500).json()["status"] == "waiting_for_sign_off"
    assert answer(pay(client, "CLM-1003", 1500)) == OVER_LIMIT
    held = pay(client, "CLM-1003", 900)
    assert held.status_code == 403
    assert "held until a handler signs it off" in held.json()["detail"]
    claim = client.get("/api/claims/CLM-1003").json()
    assert claim["payment"] is None
    assert claim["status"] == "waiting_for_sign_off"


def test_a_payment_over_the_limit_gets_one_answer_on_any_claim(client):
    start(client, "CLM-1002")
    approved(client, "CLM-1003", 1500)
    sign_off(client, "CLM-1003")
    before = client.get("/api/claims").json()
    for claim_id in ("CLM-1001", "CLM-1002", "CLM-1003", "CLM-9999"):
        assert answer(pay(client, claim_id, 1500)) == OVER_LIMIT
    assert client.get("/api/claims").json() == before
    set_limit(client, 2000)
    assert pay(client, "CLM-1001", 1500).status_code == 409
    assert "over $2,000.00" in pay(client, "CLM-1001", 2000.01).json()["detail"]


def test_a_sign_off_pays_the_claim_once(client):
    approved(client, "CLM-1003", 1500)
    signed = sign_off(client, "CLM-1003").json()
    assert signed["status"] == "decided"
    assert signed["sign_off"]["handler_id"] == "HND-01"
    assert signed["sign_off"]["handler_name"] == "Dana Whitfield"
    assert signed["payment"]["amount"] == 1500
    assert signed["payment"]["signed_off_by"] == "HND-01"
    assert signed["payment"]["signed_off_at"] == signed["sign_off"]["signed_off_at"]
    assert sign_off(client, "CLM-1003").status_code == 409
    assert payments_made() == 1
    assert client.get("/api/claims/CLM-1003").json() == signed


def test_a_limit_that_falls_before_the_payment_has_a_handler_sign_it_off(client):
    assert approved(client, "CLM-1001", 800).json()["status"] == "in_progress"
    approved(client, "CLM-1002", 300)
    set_limit(client, 500)
    assert "over $500.00" in pay(client, "CLM-1001", 800).json()["detail"]
    held = client.get("/api/claims/CLM-1001").json()
    assert (held["status"], held["payment"]) == ("waiting_for_sign_off", None)
    assert held["decision"]["approval_limit"] == 500
    assert sign_off(client, "CLM-1001").json()["payment"]["amount"] == 800
    assert pay(client, "CLM-1002", 800).status_code == 403
    assert client.get("/api/claims/CLM-1002").json()["status"] == "in_progress"
    assert pay(client, "CLM-1002", 300).status_code == 200


def test_a_limit_that_rises_still_leaves_a_held_payout_to_a_handler(client):
    approved(client, "CLM-1003", 1500)
    set_limit(client, 2000)
    assert pay(client, "CLM-1003", 1500).status_code == 403
    assert sign_off(client, "CLM-1003").json()["payment"]["amount"] == 1500


def hold(client, claim_id):
    return client.post(f"/api/claims/{claim_id}/hold")


def test_a_payment_the_gateway_refused_waits_for_a_handler(client):
    set_limit(client, 2000)
    assert approved(client, "CLM-1001", 1500).json()["decision"]["held_for"] is None
    held = hold(client, "CLM-1001").json()
    assert (held["status"], held["payment"]) == ("waiting_for_sign_off", None)
    assert held["decision"]["held_for"] == "gateway"
    assert hold(client, "CLM-1001").json() == held
    assert sign_off(client, "CLM-1001").json()["payment"]["amount"] == 1500
    assert hold(client, "CLM-1001").status_code == 409
    assert payments_made() == 1


def test_only_an_approval_still_to_be_paid_is_held(client):
    assert answer(hold(client, "CLM-1001"))[0] == 409
    start(client, "CLM-1001")
    refused = (409, "Claim CLM-1001 is not approved, so it can't be paid")
    assert answer(hold(client, "CLM-1001")) == refused
    decide(client, "CLM-1001", "decline", 0)
    assert answer(hold(client, "CLM-1001")) == refused
    approved(client, "CLM-1002", 420)
    pay(client, "CLM-1002", 420)
    assert answer(hold(client, "CLM-1002")) == (409, "Claim CLM-1002 is decided")
    approved(client, "CLM-1003", 1500)
    waiting = (409, "Claim CLM-1003 is waiting for sign-off")
    assert answer(hold(client, "CLM-1003")) == waiting
    assert hold(client, "CLM-9999").status_code == 404


def test_payment_must_be_the_payout(client):
    approved(client, "CLM-1001", 420)
    response = pay(client, "CLM-1001", 400)
    assert response.status_code == 422
    assert response.json()["detail"] == (
        "The payment must be the approved payout of $420.00"
    )
    assert client.get("/api/claims/CLM-1001").json()["payment"] is None


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_decline_and_refer_are_not_paid(client, decision):
    start(client, "CLM-1004")
    response = decide(client, "CLM-1004", decision, 0)
    assert response.json()["status"] == "decided"
    assert response.json()["decision"]["payout"] == 0
    assert pay(client, "CLM-1004", 10).status_code == 409


def test_state_checks(client):
    assert decide(client, "CLM-1001", "decline", 0).status_code == 409
    assert pay(client, "CLM-1001", 10).status_code == 409
    approved(client, "CLM-1001", 420)
    assert sign_off(client, "CLM-1001").status_code == 409
    approved(client, "CLM-1003", 1500)
    assert sign_off(client, "CLM-9999").status_code == 404
    assert start(client, "CLM-9999").status_code == 404


def test_only_a_handler_who_can_approve_over_the_limit_signs_off(client):
    approved(client, "CLM-1003", 1500)
    response = sign_off(sign_in(client, MARCUS), "CLM-1003")
    assert response.status_code == 403
    assert response.json()["detail"] == (
        "Marcus Oyelaran can't do this. It needs a handler who can sign off payouts"
        " over the approval limit"
    )
    claim = client.get("/api/claims/CLM-1003").json()
    assert (claim["status"], claim["sign_off"]) == ("waiting_for_sign_off", None)


@pytest.mark.parametrize(
    ("decision", "payout"),
    [("approve", 0), ("decline", 10), ("refer", 5), ("maybe", 0), ("approve", -5)],
)
def test_decision_input_checks(client, decision, payout):
    start(client, "CLM-1001")
    assert decide(client, "CLM-1001", decision, payout).status_code == 422


def test_payment_input_checks(client):
    approved(client, "CLM-1001", 420)
    assert pay(client, "CLM-1001", 0).status_code == 422
