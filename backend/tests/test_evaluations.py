import json

import httpx
import pytest

from backend import agent_service
from backend.db import DATA

WHY = {"why": "The service was restarted"}
RUN = {"agents": 5}
QUEUE, HELD_OUT = "evaluation", "held_out"
FILES = {QUEUE: "decisions.json", HELD_OUT: "held_out_decisions.json"}


def key(claim_set):
    """The handlers' decisions on a set, by claim."""
    text = (DATA / "evals" / FILES[claim_set]).read_text(encoding="utf-8")
    return {decision["claim_id"]: decision for decision in json.loads(text)}


def start(client, claim_set=QUEUE, tiny=True, **chosen):
    body = {**RUN, "claim_set": claim_set, "tiny": tiny, **chosen}
    return client.post("/api/evaluations", json=body)


def details(client, run_id=1):
    return client.get(f"/api/evaluations/{run_id}").json()


def decide(client, claim_id, decision, payout=0.0):
    client.post(f"/api/claims/{claim_id}/start", json={"thread_id": "t1"})
    answer = client.post(
        f"/api/claims/{claim_id}/decision",
        json={
            "decision": decision,
            "payout": payout,
            "reason": "The wording settles it.",
            "policy_section": "Section 5, Baggage and Personal Effects",
        },
    )
    assert answer.status_code == 200


def spend(client, claim_id, cost, run_id=1):
    started = client.post(f"/api/claims/{claim_id}/work", json={"run_id": run_id})
    work_id = started.json()["work_id"]
    call = {"tokens_in": 10, "tokens_out": 5, "cost": cost, "steps": []}
    client.post(f"/api/work/{work_id}/model-calls", json=call)
    client.post(f"/api/work/{work_id}/finish")


@pytest.mark.parametrize("claim_set", [QUEUE, HELD_OUT])
@pytest.mark.parametrize(("tiny", "count"), [(False, 25), (True, 5)])
def test_an_evaluation_works_copies_of_a_set(client, claim_set, tiny, count):
    before = client.get("/api/claims").json()
    run = start(client, claim_set, tiny).json()
    assert (run["kind"], run["status"], len(run["claims"])) == (
        "evaluation",
        "running",
        count,
    )
    assert {claim["status"] for claim in run["claims"]} == {"waiting"}
    copied = {claim["copied_from"] for claim in details(client)["claims"]}
    wanted = {i for i, d in key(claim_set).items() if d["tiny"] or not tiny}
    assert copied == wanted
    assert client.get("/api/claims").json() == before
    assert client.get("/api/dispatches/current").json() is None


def test_a_copy_starts_afresh_when_the_original_is_decided(client):
    original = next(iter(key(QUEUE)))
    decide(client, original, "decline")
    start(client, tiny=False)
    copies = {c["copied_from"]: c for c in details(client)["claims"]}
    copy = client.get(f"/api/claims/{copies[original]['claim_id']}").json()
    assert (copy["status"], copy["decision"], copy["failures"]) == ("waiting", None, 0)


def test_a_copy_holds_nothing_from_the_handlers_decision(client):
    run = start(client, HELD_OUT).json()
    decisions = key(HELD_OUT)
    for claim in details(client)["claims"]:
        copy = client.get(f"/api/claims/{claim['claim_id']}")
        assert copy.json()["claim_id"] == claim["claim_id"]
        assert claim["copied_from"] not in copy.text
        assert decisions[claim["copied_from"]]["reason"] not in copy.text
        assert copy.json()["evaluation_id"] == run["run_id"]
        assert copy.json()["decision"] is None
        assert not [name for name in copy.json() if "handler" in name]
    for text in (json.dumps(run), client.get("/api/runs/1").text):
        assert "handler_" not in text
        assert "copied_from" not in text
    assert run["claims"][0]["claim_id"] == "CLM-100101"


def test_a_dispatch_never_works_copies(client):
    run = start(client).json()
    copy = run["claims"][0]["claim_id"]
    client.post(f"/api/claims/{copy}/start", json={"thread_id": "t1"})
    assert client.post("/api/runs/stop", json=WHY).json() == [1]
    dispatch = client.post("/api/dispatches", json=RUN).json()
    worked = {claim["claim_id"] for claim in dispatch["claims"]}
    assert (len(worked), copy in worked) == (25, False)
    assert client.get("/api/dispatches/current").json()["run_id"] == 2


def test_nobody_signs_off_a_copy(client):
    copy = start(client).json()["claims"][0]["claim_id"]
    decide(client, copy, "approve", 3750)
    refused = client.post(f"/api/claims/{copy}/sign-off")
    assert refused.status_code == 409
    assert "evaluation's copy" in refused.json()["detail"]
    assert client.get(f"/api/claims/{copy}").json()["status"] == "awaiting_sign_off"


def test_the_measures_match_ones_worked_out_by_hand(client):
    """25 answers: right but for five, each a different kind of mistake."""
    start(client, tiny=False)
    claims = details(client)["claims"]
    approved = [c for c in claims if c["handler_decision"] == "approve"]
    declined = [c for c in claims if c["handler_decision"] == "decline"]
    over, near, refused, referred = (c["claim_id"] for c in approved[:4])
    wrongly_paid, undecided = declined[0]["claim_id"], approved[4]["claim_id"]
    for claim in claims:
        claim_id = claim["claim_id"]
        answer = claim["handler_decision"], claim["handler_payout"]
        if claim_id == over:
            answer = "approve", claim["handler_payout"] + 1.01
        elif claim_id == near:
            answer = "approve", claim["handler_payout"] + 1
        elif claim_id == refused:
            answer = "decline", 0
        elif claim_id == referred:
            answer = "refer", 0
        elif claim_id == wrongly_paid:
            answer = "approve", 300
        if claim_id != undecided:
            decide(client, claim_id, *answer)
        spend(client, claim_id, 0.002)
    running = details(client)
    assert (running["status"], running["scores"]) == ("running", None)
    assert running["decided_count"] == 24
    client.post("/api/evaluations/1/finish")
    [listed] = client.get("/api/evaluations").json()
    scores = listed["scores"]
    assert scores["decision_accuracy"] == pytest.approx(21 / 25)
    assert scores["accuracy"] == pytest.approx(20 / 25)
    # $1.01 + $1.00 + $1,500 + $50 + $300 + $50 for the claim it never decided
    assert scores["cost_of_mistakes"] == 1902.01
    # The 6 claims the handlers referred, one more it referred, and the undecided
    assert scores["straight_through"] == pytest.approx(17 / 25)
    assert scores["cost_per_claim"] == pytest.approx(0.002)
    assert listed["cost"] == pytest.approx(0.05)
    assert scores["seconds_per_claim"] >= 0
    shown = details(client)
    assert shown["scores"] == scores
    marks = {c["claim_id"]: (c["right"], c["mistake_cost"]) for c in shown["claims"]}
    assert marks[over] == (False, 1.01)
    assert marks[near] == (True, 1)
    assert marks[undecided] == (False, 50)
    assert sum(right for right, _ in marks.values()) == 20


def test_an_evaluation_records_what_it_ran_with(client, monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    start(client, HELD_OUT)
    monkeypatch.delenv("MODEL_NAME")
    client.post("/api/runs/stop", json=WHY)
    start(client, QUEUE, False)
    newest, stopped = client.get("/api/evaluations").json()
    assert (newest["run_id"], newest["claim_set"], newest["tiny"]) == (2, QUEUE, False)
    assert (newest["agents"], newest["effort"], newest["claim_count"]) == (
        5,
        "none",
        25,
    )
    assert (newest["version"], newest["model"]) == (1, "openai/gpt-6-luna")
    assert (stopped["claim_set"], stopped["tiny"]) == (HELD_OUT, True)
    assert (stopped["model"], stopped["effort"]) == ("openrouter/free", "default")
    assert (stopped["status"], stopped["decided_count"]) == ("stopped", 0)
    assert stopped["scores"]["straight_through"] == 0


def test_an_unknown_evaluation(client):
    client.post("/api/dispatches", json=RUN)
    assert client.get("/api/evaluations").json() == []
    assert client.get("/api/evaluations/1").status_code == 404
    assert start(client, "harder").status_code == 422


def test_an_evaluation_is_asked_for_and_never_created_by_the_backend(
    client, monkeypatch
):
    asked = []

    def handle(request):
        asked.append((request.url.path, json.loads(request.content)))
        return httpx.Response(202)

    stub = httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(agent_service, "client", stub)
    chosen = {"agents": 5, "claim_set": HELD_OUT, "tiny": True}
    answer = client.post("/api/agent/evaluations", json=chosen)
    assert (answer.status_code, answer.json()) == (202, chosen)
    assert asked == [("/evaluations", chosen)]
    assert client.get("/api/evaluations").json() == []
