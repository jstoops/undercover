import pytest
from sqlalchemy import select

from backend import work as recorder
from backend.db import engine
from backend.tables import model_calls


def start(client, claim_id="CLM-1001"):
    return client.post(f"/api/claims/{claim_id}/work", json={"run_id": None})


def step(name):
    return {"thread_id": "t1", "kind": "tool_call", "name": name, "content": "{}"}


def test_a_stretch_of_work_is_timed_to_the_millisecond(client, monkeypatch):
    times = iter(["2026-07-01T09:00:00.250+00:00", "2026-07-01T09:00:41.375+00:00"])
    monkeypatch.setattr(recorder, "now", lambda: next(times))
    started = start(client).json()
    assert (started["claim_id"], started["run_id"]) == ("CLM-1001", None)
    assert (started["finished_at"], started["seconds"]) == (None, None)
    finished = client.post(f"/api/work/{started['work_id']}/finish").json()
    assert finished["seconds"] == 41.125
    again = client.post(f"/api/work/{started['work_id']}/finish")
    assert again.json() == finished


def test_a_model_call_is_recorded_with_its_steps(client):
    work_id = start(client).json()["work_id"]
    used = {"tokens_in": 1200, "tokens_out": 80, "cost": 0.00042}
    taken = [step("get_policy"), step("get_claim_history")]
    path = f"/api/work/{work_id}/model-calls"
    assert client.post(path, json={**used, "steps": taken}).status_code == 200
    assert client.post(path, json={**used, "steps": []}).status_code == 200
    with engine().connect() as db:
        rows = db.execute(select(model_calls)).mappings().all()
    assert [dict(row) for row in rows] == [
        {"call_id": n, "work_id": work_id, **used} for n in (1, 2)
    ]
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert [s["name"] for s in steps] == ["get_policy", "get_claim_history"]


def test_work_needs_a_known_claim_and_stretch(client):
    assert start(client, "CLM-9999").status_code == 404
    assert client.post("/api/work/9/finish").status_code == 404


@pytest.mark.parametrize("wrong", [{"cost": -1}, {"tokens_in": -1}, {"steps": [{}]}])
def test_input_checks(client, wrong):
    call = {"tokens_in": 1, "tokens_out": 1, "cost": 0, "steps": []}
    assert client.post("/api/work/1/model-calls", json=call | wrong).status_code == 422
