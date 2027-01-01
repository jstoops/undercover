from sqlalchemy import update

from backend.db import engine
from backend.tables import claims, steps, work
from backend.tests.stubs import decide, start_dispatch

WHY = {"why": "The agent broke off"}


def start_claim(client, claim_id):
    client.post(f"/api/claims/{claim_id}/start", json={"thread_id": "t1"})


def start_work(client, claim_id, run_id):
    started = client.post(f"/api/claims/{claim_id}/work", json={"run_id": run_id})
    return started.json()["work_id"]


def settle(client, claim_id, decision, payout=0.0):
    start_claim(client, claim_id)
    decide(client, claim_id, decision, payout)


def current(client):
    return client.get("/api/dispatches/current").json()


def at(table, **values):
    """Set values on every row of a table, such as times the tests can't wait for."""
    with engine().begin() as db:
        db.execute(update(table).values(values))


def test_a_dispatch_lists_its_claims_oldest_first(client):
    assert current(client) is None
    settle(client, "CLM-1002", "decline")
    start_claim(client, "CLM-1003")
    run = start_dispatch()
    ran_with = {"agents": 3, "version": 1, "model": "openai/gpt-6-luna"}
    assert run | ran_with | {"effort": "low"} == run
    assert (run["run_id"], run["kind"], run["status"]) == (1, "dispatch", "running")
    assert (run["started_at"], run["finished_at"]) == (run["started_at"], None)
    assert run["cost"] == 0
    submitted = [(c["submitted_on"], c["claim_id"]) for c in run["claims"]]
    assert submitted == sorted(submitted)
    statuses = {c["claim_id"]: c["status"] for c in run["claims"]}
    assert len(statuses) == 25
    assert "CLM-1002" not in statuses
    assert statuses["CLM-1003"] == "in_progress"
    assert current(client)["claims"] == client.get("/api/runs/1").json()["claims"]


def test_finish_a_run(client):
    start_dispatch()
    run = client.post("/api/runs/1/finish").json()
    assert run["status"] == "finished"
    assert run["finished_at"]
    again = client.post("/api/runs/1/finish")
    assert (again.status_code, again.json()["detail"]) == (409, "Run 1 is finished")
    assert client.post("/api/runs/99/finish").status_code == 404
    late = client.post("/api/runs/1/failure", json=WHY)
    assert (late.status_code, current(client)["status"]) == (409, "finished")


def test_a_stopped_runs_work_ends_at_its_last_step(client):
    start_dispatch()
    start_claim(client, "CLM-1001")
    start_work(client, "CLM-1001", 1)
    alone = start_work(client, "CLM-1002", None)
    step = {"thread_id": "t1", "kind": "tool_call", "name": "get_claim", "content": ""}
    client.post("/api/claims/CLM-1001/steps", json=step)
    at(work, started_at="2026-07-01T09:00:00.000+00:00")
    at(steps, created_at="2026-07-01T09:00:07.500+00:00")
    client.post("/api/runs/1/failure", json=WHY)
    run = current(client)
    assert run["status"] == "stopped"
    assert run["finished_at"] == "2026-07-01T09:00:07.500+00:00"
    worked = {c["claim_id"]: c for c in run["claims"]}["CLM-1001"]
    assert (worked["status"], worked["failures"]) == ("in_progress", 0)
    assert worked["seconds"] == 7.5
    left = client.post(f"/api/work/{alone}/finish").json()
    assert left["finished_at"] != run["finished_at"]


def test_a_run_stopped_before_any_work_took_no_time(client):
    start_dispatch()
    start_work(client, "CLM-1001", 1)
    client.post("/api/runs/1/failure", json=WHY)
    run = current(client)
    assert {c["seconds"] for c in run["claims"]} == {0}
    assert run["seconds"] < 5


def test_a_run_keeps_its_own_cost_and_time(client):
    call = {"tokens_in": 10, "tokens_out": 5, "steps": []}
    for run_id, cost in [(1, 0.25), (2, 0.5), (2, 0.125)]:
        start_dispatch()
        work_id = start_work(client, "CLM-1001", run_id)
        client.post(f"/api/work/{work_id}/model-calls", json=call | {"cost": cost})
        client.post(f"/api/work/{work_id}/finish")
    costs = [client.get(f"/api/runs/{n}").json()["cost"] for n in (1, 2, 3)]
    assert costs == [0.25, 0.625, 0]


def test_the_summary_comes_from_the_records(client):
    at(claims, failures=1)
    kept = [f"CLM-{n}" for n in range(1001, 1008)]
    start_dispatch()
    settle(client, kept[0], "approve", 420)
    client.post(f"/api/claims/{kept[0]}/payment", json={"amount": 420})
    settle(client, kept[1], "approve", 3750)
    settle(client, kept[2], "decline")
    settle(client, kept[3], "refer")
    start_claim(client, kept[4])
    failure = {"thread_id": "t1", "reason": "Boom"}
    client.post(f"/api/claims/{kept[4]}/failure", json=failure)
    start_claim(client, kept[5])
    assert current(client)["summary"] is None
    client.post("/api/runs/1/finish")
    summary = current(client)["summary"]
    waiting = summary.pop("waiting")
    assert summary == {
        "approved": 2,
        "declined": 1,
        "referred": 1,
        "waiting_for_sign_off": [{"claim_id": kept[1], "payout": 3750}],
        "sent_back": [],
        "left_for_handler": [kept[4]],
        "in_progress": [kept[5]],
    }
    assert (len(waiting), kept[6] in waiting) == (20, True)
    client.post(f"/api/claims/{kept[1]}/sign-off")
    after = current(client)["summary"]
    assert (after["approved"], after["waiting_for_sign_off"]) == (2, [])
    assert after["in_progress"] == [kept[5]]


def test_a_dispatch_has_1_to_25_claim_agents(client):
    for agents in (0, 26):
        asked = client.post("/api/agent/dispatches", json={"agents": agents})
        assert asked.status_code == 422
    assert current(client) is None
