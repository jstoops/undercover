"""Every decision record holds what claims manual section 14 asks for."""

import pytest
from sqlalchemy import update

from backend.db import engine
from backend.tables import claims
from backend.tests.stubs import calculated, decide

CLAIM = "CLM-1001"
MAKER = "UnderCover Agent, version 1"
NO_PAYOUT = "an approval needs a payout above zero"
PAYS_NOTHING = "a decline or a referral has a payout of zero"


def start(client, thread_id="t1"):
    client.post(f"/api/claims/{CLAIM}/start", json={"thread_id": thread_id})


def approve(client, payout, **changed):
    """Record an approval without the helper's calculation."""
    record = {
        "decision": "approve",
        "payout": payout,
        "reason": "The delay was covered.",
        "section": "Section 3, Trip Delay",
        "decided_by": MAKER,
    }
    return client.post(f"/api/claims/{CLAIM}/decision", json=record | changed)


def taxi(client, amount):
    line = {"description": "Taxi", "amount": amount, "kind": "expense"}
    claimed = {
        "benefit": "trip_delay",
        "lines": [line | {"quantity": 1, "nights": 0, "hours": 0}],
        "paid_by_others": 0,
    }
    answer = client.post(f"/api/claims/{CLAIM}/payout", json=claimed)
    assert answer.json()["payout"] == amount


@pytest.mark.parametrize("claim_id", [CLAIM, "CLM-9999"])
@pytest.mark.parametrize(
    ("record", "missing"),
    [
        ({"decision": "decline", "reason": " "}, "reason is blank"),
        ({"decision": "decline", "section": ""}, "section is blank"),
        ({"decision": "decline", "decided_by": "\n"}, "decided_by is blank"),
        ({"decision": "approve", "payout": 0}, NO_PAYOUT),
        ({"decision": "approve", "payout": -5}, NO_PAYOUT),
        ({"decision": "decline", "payout": 10}, PAYS_NOTHING),
        ({"decision": "refer", "payout": 5}, PAYS_NOTHING),
    ],
)
def test_an_incomplete_record_is_refused_whatever_the_claim(
    client, claim_id, record, missing
):
    start(client)
    refused = decide(client, claim_id, **record)
    assert refused.status_code == 422
    [wrong] = refused.json()["detail"]
    assert wrong["msg"] == f"Value error, Claims manual section 14: {missing}"
    assert client.get(f"/api/claims/{CLAIM}").json()["decision"] is None


def test_an_approval_needs_a_calculation_from_this_try(client):
    start(client)
    detail = "Claims manual section 14: an approval needs a calculation of its payout"
    assert approve(client, 80).json()["detail"] == detail
    taxi(client, 80)
    failure = {"thread_id": "t1", "reason": "The model provider timed out"}
    client.post(f"/api/claims/{CLAIM}/failure", json=failure)
    start(client, "t2")
    refused = approve(client, 80)
    assert (refused.status_code, refused.json()["detail"]) == (422, detail)


def test_an_approval_pays_what_the_last_calculation_gave(client):
    start(client)
    taxi(client, 80)
    taxi(client, 90)
    for payout in (80, 89.99):
        refused = approve(client, payout)
        assert refused.status_code == 422
        assert refused.json()["detail"] == (
            f"Claims manual section 14: the payout of ${payout:.2f} isn't the"
            " calculation's, which is $90.00"
        )
    assert approve(client, 90).status_code == 200


def test_an_approval_holds_the_whole_record(client):
    start(client)
    taxi(client, 80)
    held = approve(client, 80).json()["decision"]
    assert held.pop("decided_at")
    assert held == {
        "decision": "approve",
        "payout": 80,
        "calculation": {"lines": [{"step": "Taxi", "amount": 80}], "payout": 80},
        "section": "Section 3, Trip Delay",
        "reason": "The delay was covered.",
        "decided_by": MAKER,
        "manual_version": "2026.2",
        "approval_limit": 1000,
        "held_for": None,
    }


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_a_decision_that_pays_nothing_holds_no_calculation(client, decision):
    start(client)
    taxi(client, 80)
    held = decide(client, CLAIM, decision, decided_by="Security check")
    record = held.json()["decision"]
    assert (record["calculation"], record["decided_by"]) == (None, "Security check")
    assert record["manual_version"] == "2026.2"


def test_repeating_a_decision_keeps_its_first_maker(client):
    start(client)
    first = decide(client, CLAIM, "approve", 80).json()
    calculated(CLAIM, 90)
    again = approve(
        client,
        80,
        reason=first["decision"]["reason"],
        section=first["decision"]["section"],
        decided_by="UnderCover Agent, version 2",
    )
    assert (again.status_code, again.json()) == (200, first)


def test_a_calculation_on_a_claim_nobody_started_is_never_used(client):
    taxi(client, 80)
    with engine().begin() as db:
        db.execute(update(claims).values(status="in_progress"))
    assert approve(client, 80).status_code == 422
