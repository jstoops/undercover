"""What a round's records add up to: its versions' scores, its spending, its limits."""

import pytest
from sqlalchemy import update

from backend.db import engine
from backend.models import AllowedModel, ModelChoice
from backend.settings import allowed_models
from backend.spending import estimate, round_costs
from backend.tables import runs
from backend.tests.test_configuration import add_version
from backend.tests.test_evaluations import decide, spend

LUNA = ModelChoice(model="openai/gpt-6-luna", effort="low")
GEMINI = ModelChoice(model="google/gemini-3.5-flash-lite", effort="low")
WHOLE = {"agents": 5, "claim_set": "held_out", "tiny": False}


def start_round(client):
    started = client.post("/api/rounds", json={"handler_id": "HND-01"})
    return started.json()["round_id"]


def evaluate(client, **chosen):
    """Run an evaluation that decides nothing, and return its run's id."""
    run = client.post("/api/evaluations", json=WHOLE | chosen).json()
    client.post(f"/api/evaluations/{run['run_id']}/finish")
    return run["run_id"]


def put_in_round(run_id, round_id=1, **changed):
    with engine().begin() as db:
        mine = update(runs).where(runs.c.run_id == run_id)
        db.execute(mine.values(round_id=round_id, **changed))


def test_a_versions_scores_count_only_the_whole_sets_its_rounds_ran(client):
    start_round(client)
    add_version(2, "rolled_back")
    evaluate(client)  # Started on the Scoreboard.
    assert client.get("/api/scores").json() == []
    put_in_round(evaluate(client))
    put_in_round(evaluate(client))
    put_in_round(evaluate(client), status="stopped")
    put_in_round(evaluate(client), version=2)
    listed = client.get("/api/scores").json()
    assert [(s["version"], s["held_out_runs"]) for s in listed] == [(1, 2), (2, 1)]
    assert listed[0]["evaluation"] is None


def test_a_round_starts_with_the_evaluations_its_version_lacks(client):
    start_round(client)
    put_in_round(evaluate(client, claim_set="evaluation"))
    [shown] = client.get("/api/rounds").json()
    assert (shown["stage"], shown["evaluation"]) == ("first_evaluations", 2)
    run = client.post("/api/rounds/1/evaluations").json()
    assert (run["round_id"], run["agents"], len(run["claims"])) == (1, 25, 25)
    shown = client.get("/api/evaluations").json()[0]
    assert (shown["claim_set"], shown["tiny"]) == ("held_out", False)


def test_a_rounds_cost_is_its_calls_its_evaluations_and_the_judge(client):
    start_round(client)
    run = client.post("/api/rounds/1/evaluations").json()
    first, second = (claim["claim_id"] for claim in run["claims"][:2])
    for claim_id, cost in ((first, 0.002), (second, 0.004)):
        decide(client, claim_id, "decline")
        spend(client, claim_id, cost, run_id=run["run_id"])
    client.post(f"/api/evaluations/{run['run_id']}/finish")
    called = {"tokens_in": 10, "tokens_out": 5, "cost": 0.01}
    client.post("/api/rounds/1/calls", json=called)
    client.post("/api/rounds/1/stop")
    # A call already on its way when a round is stopped still counts.
    assert client.post("/api/rounds/1/calls", json=called).status_code == 200
    [shown] = client.get("/api/rounds").json()
    assert shown["cost"] == {
        "improver": pytest.approx(0.02),
        "evaluations": pytest.approx(0.006),
        "judge": pytest.approx(0.00004),
        "total": pytest.approx(0.02604),
    }
    with engine().connect() as db:
        assert round_costs(db)[99].total == 0


def test_the_estimate_for_a_model_with_runs_and_one_without(client):
    """Luna's dearest run cost $0.003 a claim. Gemini's output is 5 times dearer."""
    for cost in (0.003, 0.001):
        run = client.post("/api/evaluations", json=WHOLE).json()
        claim_id = run["claims"][0]["claim_id"]
        decide(client, claim_id, "decline")
        spend(client, claim_id, cost, run_id=run["run_id"])
        client.post(f"/api/evaluations/{run['run_id']}/finish")
    allowed = allowed_models()
    with engine().connect() as db:
        assert estimate(db, 75, LUNA, LUNA, allowed) == pytest.approx(0.225)
        assert estimate(db, 75, GEMINI, LUNA, allowed) == pytest.approx(1.125)
        free = AllowedModel(model="free", efforts=["low"], price_in=0, price_out=0)
        unknown = ModelChoice(model="free", effort="low")
        assert estimate(db, 75, GEMINI, unknown, [*allowed, free]) == 0


def test_the_models_limits_hold_whatever_the_service_sends(client):
    start_round(client)
    sent = {
        "kind": "change",
        "instructions": "Be fair.",
        "model": "another/model",
        "effort": "low",
        "reason": "r",
    }
    refused = client.post("/api/rounds/1/proposals", json=sent)
    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        "another/model at low isn't allowed",
    )
    allowed = sent | {"model": LUNA.model}
    assert client.post("/api/rounds/1/proposals", json=allowed).status_code == 200
    assert client.post("/api/rounds/1/proposals", json=allowed).status_code == 409
    wrong = {"handler_id": "HND-01", "approved": True, "reason": None}
    gone = client.post("/api/rounds/1/decision", json=wrong | {"proposal_id": 9})
    assert gone.status_code == 409
    assert client.post("/api/rounds/1/verdict").status_code == 409
    client.post("/api/rounds/1/decision", json=wrong | {"proposal_id": 1})
    early = client.post("/api/rounds/1/verdict").json()["detail"]
    assert early == "Version 2 is still being evaluated"
    assert client.post("/api/rounds/1/proposals", json=allowed).status_code == 409
    client.post("/api/rounds/1/finish")
    [shown] = client.get("/api/rounds").json()
    assert (shown["kept"], shown["why"]) == (
        False,
        "The improver ended the round without testing it",
    )
    assert client.get("/api/rounds/9/brief").status_code == 404
