"""Many requests at once share the backend's few connections, and none is starved."""

import time
from concurrent.futures import ThreadPoolExecutor

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import event

from backend import agent_service, db
from backend.main import app
from backend.tests.stubs import DANA, decide, sign_in

REQUESTS = 60  # More than the 40 threads that answer requests.


def test_requests_wait_their_turn_for_a_connection(client):
    held, peak = 0, 0

    def taken(*_):
        nonlocal held, peak
        held += 1
        peak = max(peak, held)
        time.sleep(0.01)

    def returned(*_):
        nonlocal held
        held -= 1

    event.listen(db.engine(), "checkout", taken)
    event.listen(db.engine(), "checkin", returned)
    with TestClient(app) as one_loop, ThreadPoolExecutor(REQUESTS) as pool:
        sign_in(one_loop, DANA)
        answers = pool.map(lambda _: one_loop.get("/api/claims"), range(REQUESTS))
        assert {answer.status_code for answer in answers} == {200}
    assert 1 < peak <= db.MAX_CONNECTIONS
    assert held == 0


def test_asking_the_agent_holds_no_connection(client, monkeypatch):
    """With one connection in all, the agent can still read while it is being asked."""
    monkeypatch.setattr(db, "MAX_CONNECTIONS", 1)
    read = []

    def agent(request):
        read.append(client.get("/api/claims/CLM-1003").json()["status"])
        return httpx.Response(200, json={"accepted": True})

    stub = httpx.Client(transport=httpx.MockTransport(agent))
    monkeypatch.setattr(agent_service, "client", stub)
    client.post("/api/claims/CLM-1003/start", json={"thread_id": "t1"})
    decide(client, "CLM-1003", "approve", 1500)
    assert client.post("/api/claims/CLM-1003/sign-off").status_code == 200
    assert read == ["decided"]


def test_two_sign_offs_at_once_pay_once(client):
    for number in range(1001, 1009):
        claim_id = f"CLM-{number}"
        client.post(f"/api/claims/{claim_id}/start", json={"thread_id": claim_id})
        decide(client, claim_id, "approve", 1500)
        path = f"/api/claims/{claim_id}/sign-off"
        with ThreadPoolExecutor(2) as pool:
            both = list(pool.map(client.post, [path, path]))
        assert sorted(answer.status_code for answer in both) == [200, 409]
