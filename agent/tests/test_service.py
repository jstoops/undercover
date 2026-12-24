import threading

import httpx
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import select

from agent import api, dispatcher, service
from agent.tests.stubs import calls, claim_agent, decision, script, work_claim
from backend import agent_service
from backend.db import engine
from backend.tables import sign_offs

CLAIM = "CLM-1003"


@pytest.fixture
def held(backend):
    """A claim agent whose claim waits for a sign-off."""
    decide = calls("decide_claim", decision(CLAIM, "approve", 3750), "1")
    claims = claim_agent(script(decide), InMemorySaver())
    work_claim(CLAIM, claims)
    return claims


def sign_off(backend):
    return backend.post(f"/api/claims/{CLAIM}/sign-off", json={"handler_id": "HND-01"})


def claim(backend, claim_id=CLAIM):
    return backend.get(f"/api/claims/{claim_id}").json()


def test_a_sign_off_reaches_the_service_which_pays_once(backend, held, monkeypatch):
    app = TestClient(service.create_app(held))
    monkeypatch.setattr(agent_service, "client", app)
    answer = sign_off(backend)
    assert answer.json()["status"] == "in_progress"
    paid = claim(backend)
    assert paid["status"] == "decided"
    assert paid["payment"]["amount"] == 3750
    assert paid["payment"]["signed_off_by"] == "HND-01"
    assert paid["payment"]["signed_off_at"]
    again = app.post(f"/claims/{CLAIM}/resume")
    assert (again.status_code, again.json()) == (202, {"claim_id": CLAIM})
    assert claim(backend) == paid


def test_the_sign_off_is_saved_before_the_service_is_called(backend, held, monkeypatch):
    seen = []

    def answer(request):
        with engine().connect() as db:
            seen.append((request.url.path, db.execute(select(sign_offs)).first()))
        return httpx.Response(202)

    stub = httpx.Client(transport=httpx.MockTransport(answer))
    monkeypatch.setattr(agent_service, "client", stub)
    sign_off(backend)
    [(path, saved)] = seen
    assert path == f"/claims/{CLAIM}/resume"
    assert saved.handler_id == "HND-01"


def test_a_sign_off_stands_when_the_service_is_away(backend, held, monkeypatch, caplog):
    def refuse(request):
        raise httpx.ConnectError("Nobody is listening")

    stub = httpx.Client(transport=httpx.MockTransport(refuse))
    monkeypatch.setattr(agent_service, "client", stub)
    assert sign_off(backend).status_code == 200
    assert "The agent will pay CLM-1003 on its next run" in caplog.text
    waiting = claim(backend)
    assert (waiting["status"], waiting["payment"]) == ("in_progress", None)
    assert work_claim(CLAIM, held) == "CLM-1003: approve $3,750.00, paid"


def test_the_service_leaves_an_undecided_claim_alone(backend, held):
    backend.post("/api/claims/CLM-1001/start", json={"thread_id": "t1"})
    before = claim(backend, "CLM-1001")
    app = TestClient(service.create_app(held))
    assert app.post("/claims/CLM-1001/resume").status_code == 202
    assert claim(backend, "CLM-1001") == before


@pytest.fixture
def busy(backend, monkeypatch):
    """A service whose dispatches wait, once they have started, to be let go."""
    started, release = threading.Event(), threading.Event()

    def work_run(run, claims):
        started.set()
        release.wait(10)
        api.finish_run(run["run_id"])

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
    assert second.json()["detail"] == "A dispatch or an evaluation is already running"
    assert (answers[0].status_code, answers[0].json()) == (202, {"agents": 3})
    run = backend.get("/api/dispatches/current").json()
    assert (run["run_id"], run["agents"], run["status"]) == (1, 3, "finished")
    assert (run["model"], run["effort"]) == ("stub", "low")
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
    api.start_dispatch(3, "stub", "low")
    api.start_claim("CLM-1001", "the-thread")
    api.start_work("CLM-1001", 1)
    with TestClient(service.create_app(claim_agent(script()))):
        run = backend.get("/api/dispatches/current").json()
    assert (run["status"], bool(run["finished_at"])) == ("stopped", True)
    stopped = claim(backend, "CLM-1001")
    assert (stopped["status"], stopped["failures"]) == ("in_progress", 0)
