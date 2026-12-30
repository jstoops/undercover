import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from agent import api, dispatcher, service
from agent.tests.stubs import calls, claim_agent, decision, script, work_claim
from backend import agent_service

CLAIM = "CLM-1003"


def claim(backend, claim_id):
    return backend.get(f"/api/claims/{claim_id}").json()


def test_a_sign_off_pays_with_the_service_away(backend, monkeypatch):
    def refuse(request):
        raise httpx.ConnectError("Nobody is listening")

    stub = httpx.Client(transport=httpx.MockTransport(refuse))
    monkeypatch.setattr(agent_service, "client", stub)
    decide = calls("record_decision", decision("approve", 3750), "1")
    work_claim(CLAIM, claim_agent(script(decide)))
    assert backend.post(f"/api/claims/{CLAIM}/sign-off").status_code == 200
    assert claim(backend, CLAIM)["payment"]["amount"] == 3750


@pytest.fixture
def busy(backend, monkeypatch):
    """A service whose dispatches wait, once they have started, to be let go."""
    started, release = threading.Event(), threading.Event()

    def work_run(run, claims):
        started.set()
        release.wait(10)
        api.finish_run(run)

    monkeypatch.setattr(dispatcher, "work_run", work_run)
    return TestClient(service.create_app(claim_agent(script()))), started, release


def test_a_second_start_is_refused_while_a_run_is_going(backend, busy):
    app, started, release = busy
    answers = []
    first = threading.Thread(
        target=lambda: answers.append(app.post("/dispatches", json={"agents": 3}))
    )
    first.start()
    assert started.wait(10)
    second = app.post("/dispatches", json={"agents": 5})
    release.set()
    first.join()
    assert second.status_code == 409
    assert second.json()["detail"] == "A dispatch is running. Try again once it ends"
    assert (answers[0].status_code, answers[0].json()) == (202, {"agents": 3})
    run = backend.get("/api/dispatches/current").json()
    assert (run["run_id"], run["agents"], run["status"]) == (1, 3, "finished")
    assert (run["version"], run["model"]) == (1, "openai/gpt-6-luna")
    assert app.post("/dispatches", json={"agents": 5}).status_code == 202
    assert backend.get("/api/dispatches/current").json()["agents"] == 5


def test_a_run_that_breaks_off_is_stopped_and_another_can_start(backend, monkeypatch):
    def broken(run, claims):
        raise RuntimeError("The dispatcher broke")

    monkeypatch.setattr(dispatcher, "work_run", broken)
    app = TestClient(
        service.create_app(claim_agent(script())), raise_server_exceptions=False
    )
    app.post("/dispatches", json={"agents": 3})
    assert backend.get("/api/dispatches/current").json()["status"] == "stopped"
    assert app.post("/dispatches", json={"agents": 3}).status_code == 202


def test_a_run_left_running_is_stopped_when_the_service_starts(backend):
    api.start_dispatch(3)
    api.start_claim("CLM-1001", "the-thread")
    api.start_work("CLM-1001", 1)
    with TestClient(service.create_app(claim_agent(script()))):
        run = backend.get("/api/dispatches/current").json()
    assert (run["status"], bool(run["finished_at"])) == ("stopped", True)
    stopped = claim(backend, "CLM-1001")
    assert (stopped["status"], stopped["failures"]) == ("in_progress", 0)
