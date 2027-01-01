"""A senior handler sends a held decision back to the agent with a note."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select, update

from backend import agent_service
from backend.db import engine, timestamp
from backend.tables import claims, payments
from backend.tests.stubs import MARCUS, decide, sign_in

CLAIM = "CLM-1003"
NOTE = "The deductible applies here. Look at section 1 again."


def hold(client, claim_id=CLAIM, payout=1500):
    client.post(f"/api/claims/{claim_id}/start", json={"thread_id": "t1"})
    return decide(client, claim_id, "approve", payout)


def send_back(client, claim_id=CLAIM, note=NOTE):
    return client.post(f"/api/claims/{claim_id}/send-back", json={"note": note})


def take(client, claim_id=CLAIM, resumes=False):
    return client.post(f"/api/claims/{claim_id}/take", json={"resumes": resumes})


def claim(client, claim_id=CLAIM):
    return client.get(f"/api/claims/{claim_id}").json()


def last_heard(ago):
    """Have every claim's agent last heard from this long ago."""
    with engine().begin() as db:
        then = timestamp(datetime.now(UTC) - ago)
        db.execute(update(claims).values(heard_at=then))


def dispatched(client):
    run = client.post("/api/dispatches", json={"agents": 3}).json()
    return [listed["claim_id"] for listed in run["claims"]]


def test_a_sent_back_decision_is_kept_with_its_note(client):
    decided = hold(client).json()["decision"]
    sent = send_back(client, note=f"  {NOTE}\n").json()
    assert (sent["status"], sent["decision"]) == ("sent_back", None)
    [kept] = sent["sent_back"]
    assert kept.pop("sent_back_at")
    assert kept == decided | {"note": NOTE, "sent_back_by": "Dana Whitfield"}
    step = client.get(f"/api/claims/{CLAIM}/steps").json()[-1]
    assert (step["kind"], step["name"], step["content"], step["thread_id"]) == (
        "sent_back",
        "Dana Whitfield",
        NOTE,
        "t1",
    )
    queue = {c["claim_id"]: c for c in client.get("/api/claims").json()}
    assert (queue[CLAIM]["status"], queue[CLAIM]["decision"]) == ("sent_back", None)


def test_nothing_pays_a_sent_back_decision(client):
    hold(client)
    send_back(client)
    pay = f"/api/claims/{CLAIM}/payment"
    assert client.post(pay, json={"amount": 1500}).status_code == 403
    assert client.post(pay, json={"amount": 900}).status_code == 409
    assert client.post(f"/api/claims/{CLAIM}/sign-off").status_code == 409
    take(client)
    assert client.post(pay, json={"amount": 900}).status_code == 409
    assert claim(client)["payment"] is None


@pytest.mark.parametrize("note", ["", "  \n ", "x" * 1001])
def test_a_note_is_needed_and_not_too_long(client, note):
    hold(client)
    assert send_back(client, note=note).status_code == 422
    assert claim(client)["status"] == "waiting_for_sign_off"


def test_a_note_may_take_a_thousand_characters(client):
    hold(client)
    assert send_back(client, note="x" * 1000).status_code == 200


def test_who_may_send_a_claim_back(client):
    hold(client)
    path = f"/api/claims/{CLAIM}/send-back"
    as_agent = {"Authorization": ""}
    assert client.post(path, json={"note": NOTE}, headers=as_agent).status_code == 401
    assert send_back(sign_in(client, MARCUS)).status_code == 403
    assert claim(client)["status"] == "waiting_for_sign_off"


def test_only_a_claim_waiting_for_sign_off_is_sent_back(client):
    refused = send_back(client)
    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        "Claim CLM-1003 is waiting",
    )
    hold(client)
    send_back(client)
    again = send_back(client)
    assert (again.status_code, again.json()["detail"]) == (
        409,
        "Claim CLM-1003 is sent back to the agent",
    )
    assert send_back(client, "CLM-9999").status_code == 404
    asked = {"agents": 1, "claim_set": "evaluation", "tiny": True}
    run = client.post("/api/evaluations", json=asked).json()
    copy = run["claims"][0]["claim_id"]
    hold(client, copy)
    assert send_back(client, copy).status_code == 409
    assert claim(client, copy)["status"] == "waiting_for_sign_off"


def test_a_sign_off_and_a_send_back_at_once(client):
    for number in range(1001, 1009):
        claim_id = f"CLM-{number}"
        hold(client, claim_id)
        with ThreadPoolExecutor(2) as pool:
            signed = pool.submit(client.post, f"/api/claims/{claim_id}/sign-off")
            sent = pool.submit(send_back, client, claim_id)
        both = {signed.result().status_code, sent.result().status_code}
        assert both == {200, 409}
        after = claim(client, claim_id)
        assert bool(after["payment"]) != bool(after["sent_back"])


def test_a_sent_back_claim_is_taken_once(client):
    for number in range(1001, 1007):
        claim_id = f"CLM-{number}"
        hold(client, claim_id)
        send_back(client, claim_id)
        with ThreadPoolExecutor(2) as pool:
            asked = [pool.submit(take, client, claim_id, r) for r in (True, False)]
        assert sorted(a.result().status_code for a in asked) == [200, 409]
        assert claim(client, claim_id)["status"] == "in_progress"


def test_a_dispatch_leaves_a_resumed_claim_alone_while_it_is_heard_from(client):
    hold(client)
    send_back(client)
    assert CLAIM in dispatched(client)
    assert take(client, resumes=True).json()["held"] is True
    assert CLAIM not in dispatched(client)
    last_heard(timedelta(minutes=4, seconds=50))
    assert CLAIM not in dispatched(client)
    last_heard(timedelta(minutes=5, seconds=10))
    assert claim(client)["held"] is False
    assert CLAIM in dispatched(client)
    client.post(f"/api/claims/{CLAIM}/heard")
    assert CLAIM not in dispatched(client)


def test_a_claim_taken_by_a_dispatch_is_never_held(client):
    hold(client)
    send_back(client)
    assert take(client).json()["held"] is False
    client.post(f"/api/claims/{CLAIM}/heard")
    assert claim(client)["held"] is False
    assert CLAIM in dispatched(client)


def test_a_claim_that_starts_afresh_is_no_longer_held(client):
    hold(client)
    send_back(client)
    take(client, resumes=True)
    failure = {"thread_id": "t1", "reason": "Boom"}
    client.post(f"/api/claims/{CLAIM}/failure", json=failure)
    started = client.post(f"/api/claims/{CLAIM}/start", json={"thread_id": "t2"})
    assert (started.json()["held"], started.json()["status"]) == (False, "in_progress")
    assert len(started.json()["sent_back"]) == 1


def test_a_claim_can_be_sent_back_twice_and_is_then_paid_once(client):
    hold(client)
    send_back(client)
    take(client)
    decide(client, CLAIM, "approve", 1400)
    send_back(client, note="Nearly. Check the co-payment.")
    take(client)
    # The calculation from before still counts, so the same payout needs no other.
    assert decide(client, CLAIM, "approve", 1400).json()["decision"]["payout"] == 1400
    after = client.post(f"/api/claims/{CLAIM}/sign-off").json()
    assert [sent["payout"] for sent in after["sent_back"]] == [1500, 1400]
    assert (after["status"], after["payment"]["amount"]) == ("decided", 1400)
    with engine().connect() as db:
        assert db.execute(select(func.count()).select_from(payments)).scalar() == 1


def test_a_send_back_stands_when_the_agent_is_away(client, monkeypatch, caplog):
    def away(request):
        raise httpx.ConnectError("Nobody is listening")

    stub = httpx.Client(transport=httpx.MockTransport(away))
    monkeypatch.setattr(agent_service, "client", stub)
    hold(client)
    assert send_back(client).json()["status"] == "sent_back"
    assert "The agent didn't resume CLM-1003" in caplog.text


def test_the_summary_lists_what_is_sent_back(client):
    client.post("/api/dispatches", json={"agents": 3})
    hold(client)
    send_back(client)
    client.post("/api/runs/1/finish")
    summary = client.get("/api/dispatches/current").json()["summary"]
    assert (summary["sent_back"], summary["waiting_for_sign_off"]) == ([CLAIM], [])
