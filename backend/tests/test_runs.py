import pytest
from sqlalchemy import update

from backend.db import engine
from backend.tables import steps, work

RUN = {"agents": 3, "model": "openai/gpt-6-luna", "effort": "low"}


def start_run(client, **chosen):
    return client.post("/api/dispatches", json=RUN | chosen)


def start_claim(client, claim_id):
    client.post(f"/api/claims/{claim_id}/start", json={"thread_id": "t1"})


def start_work(client, claim_id, run_id):
    started = client.post(f"/api/claims/{claim_id}/work", json={"run_id": run_id})
    return started.json()["work_id"]


def current(client):
    return client.get("/api/dispatches/current").json()


def at(table, **values):
    """Set the times on a table's rows, which the tests can't wait for."""
    with engine().begin() as db:
        db.execute(update(table).values(values))


def test_a_dispatch_lists_its_claims_oldest_first(client):
    assert current(client) is None
    start_claim(client, "CLM-1002")
    client.post(
        "/api/claims/CLM-1002/decision",
        json={
            "decision": "decline",
            "payout": 0,
            "reason": "The wording excludes it.",
            "policy_section": "Section 5, Baggage and Personal Effects",
        },
    )
    start_claim(client, "CLM-1003")
    run = start_run(client).json()
    assert run | RUN == run
    assert (run["run_id"], run["kind"], run["status"]) == (1, "dispatch", "running")
    assert (run["started_at"], run["finished_at"]) == (run["started_at"], None)
    assert run["cost"] == 0
    submitted = [(c["submitted_on"], c["claim_id"]) for c in run["claims"]]
    assert submitted == sorted(submitted)
    statuses = {c["claim_id"]: c["status"] for c in run["claims"]}
    assert len(statuses) == 24
    assert "CLM-1002" not in statuses
    assert statuses["CLM-1003"] == "in_progress"
    assert current(client)["claims"] == client.get("/api/runs/1").json()["claims"]


@pytest.mark.parametrize("wrong", [{"agents": 0}, {"agents": 26}, {"model": ""}])
def test_input_checks(client, wrong):
    assert start_run(client, **wrong).status_code == 422
    assert current(client) is None


def test_no_reasoning_effort_is_recorded_as_none(client):
    assert start_run(client, effort=None).json()["effort"] is None


def test_finish_a_run(client):
    start_run(client)
    run = client.post("/api/runs/1/finish").json()
    assert run["status"] == "finished"
    assert run["finished_at"]
    again = client.post("/api/runs/1/finish")
    assert (again.status_code, again.json()["detail"]) == (409, "Run 1 is finished")
    assert client.post("/api/runs/99/finish").status_code == 404
    assert client.post("/api/runs/stop").json() == []


def test_a_stopped_runs_work_ends_at_its_last_step(client):
    start_run(client)
    start_claim(client, "CLM-1001")
    start_work(client, "CLM-1001", 1)
    alone = start_work(client, "CLM-1002", None)
    step = {"thread_id": "t1", "kind": "tool_call", "name": "get_claim", "content": ""}
    client.post("/api/claims/CLM-1001/steps", json=step)
    at(work, started_at="2026-07-01T09:00:00.000+00:00")
    at(steps, created_at="2026-07-01T09:00:07.500+00:00")
    assert client.post("/api/runs/stop").json() == [1]
    run = current(client)
    assert run["status"] == "stopped"
    assert run["finished_at"] == "2026-07-01T09:00:07.500+00:00"
    worked = {c["claim_id"]: c for c in run["claims"]}["CLM-1001"]
    assert (worked["status"], worked["failures"]) == ("in_progress", 0)
    assert worked["seconds"] == 7.5
    left = client.post(f"/api/work/{alone}/finish").json()
    assert left["finished_at"] != run["finished_at"]


def test_a_run_stopped_before_any_work_took_no_time(client):
    start_run(client)
    start_work(client, "CLM-1001", 1)
    client.post("/api/runs/stop")
    run = current(client)
    assert {c["seconds"] for c in run["claims"]} == {0}
    assert run["seconds"] < 5


def test_a_run_keeps_its_own_cost_and_time(client):
    call = {"tokens_in": 10, "tokens_out": 5, "steps": []}
    for run_id, cost in [(1, 0.25), (2, 0.5), (2, 0.125)]:
        if run_id > 1:
            client.post("/api/runs/stop")
        start_run(client)
        work_id = start_work(client, "CLM-1001", run_id)
        client.post(f"/api/work/{work_id}/model-calls", json=call | {"cost": cost})
        client.post(f"/api/work/{work_id}/finish")
    costs = [client.get(f"/api/runs/{n}").json()["cost"] for n in (1, 2, 3)]
    assert costs == [0.25, 0.625, 0]
