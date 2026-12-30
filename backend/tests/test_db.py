"""Many requests at once share the backend's few connections, and none is starved."""

import time
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy import event

from backend import db
from backend.main import app
from backend.tests.stubs import DANA, sign_in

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
