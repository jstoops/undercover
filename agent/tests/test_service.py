import httpx
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import select

from agent import harness, service
from agent.tests.stubs import calls, claim_agent, decision, script
from backend import agent_service
from backend.db import engine
from backend.tables import sign_offs

CLAIM = "CLM-1003"


@pytest.fixture
def held(backend):
    """A claim agent whose claim waits for a sign-off."""
    decide = calls("decide_claim", decision(CLAIM, "approve", 3750), "1")
    claims = claim_agent(script(decide), InMemorySaver())
    harness.work_claim(CLAIM, claims)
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
    assert harness.pay_decided(held) == ["CLM-1003: approve $3,750.00, paid"]


def test_the_service_leaves_an_undecided_claim_alone(backend, held):
    backend.post("/api/claims/CLM-1001/start", json={"thread_id": "t1"})
    before = claim(backend, "CLM-1001")
    app = TestClient(service.create_app(held))
    assert app.post("/claims/CLM-1001/resume").status_code == 202
    assert claim(backend, "CLM-1001") == before
