"""An evaluation through the real service, dispatcher and backend, on a stub model."""

from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from agent import api, dispatcher, service, tools
from agent.tests.stubs import ClaimStub, Trace, claim_agent

COPIES = [f"CLM-10010{n}" for n in range(1, 6)]
HELD, FAILS, DECLINED = COPIES[0], COPIES[1], COPIES[2]


@pytest.fixture
def evaluated(backend):
    """The held-out set's tiny claims, evaluated: one held, one that fails twice."""
    actions = {copy: [("decline", 0)] for copy in COPIES}
    actions |= {HELD: [("approve", 3750)], FAILS: [RuntimeError("Boom")] * 2}
    saver, trace = InMemorySaver(), Trace()
    claims = claim_agent(ClaimStub(actions=actions), saver, [trace])
    app = TestClient(service.create_app(claims))
    chosen = {"agents": 5, "claim_set": "held_out", "tiny": True}
    assert app.post("/evaluations", json=chosen).status_code == 202
    return saver, trace


def test_every_copy_is_worked_and_its_progress_cleared(backend, evaluated):
    saver, trace = evaluated
    [evaluation] = backend.get("/api/evaluations").json()
    assert (evaluation["status"], evaluation["model"]) == (
        "finished",
        "openai/gpt-6-luna",
    )
    assert (evaluation["effort"], evaluation["agents"]) == ("none", 5)
    assert (evaluation["claim_count"], evaluation["decided_count"]) == (5, 4)
    assert evaluation["cost"] > 0
    statuses = {copy: api.get_claim(copy)["status"] for copy in COPIES}
    assert (statuses[HELD], statuses[FAILS], statuses[DECLINED]) == (
        "awaiting_sign_off",
        "left_for_handler",
        "decided",
    )
    assert not list(saver.list(None))
    assert set(map(tuple, trace.sessions.values())) == {("evaluation-1",)}
    assert len(trace.sessions) == 6
    queue = backend.get("/api/claims").json()
    assert {claim["status"] for claim in queue} == {"waiting"}


def test_a_held_claim_in_a_dispatch_keeps_its_progress(backend):
    saver = InMemorySaver()
    actions = {f"CLM-{n}": [("decline", 0)] for n in range(1001, 1026)}
    actions["CLM-1003"] = [("approve", 3750)]
    claims = claim_agent(ClaimStub(actions=actions), saver)
    dispatcher.work_run(api.start_dispatch(5), claims)
    thread_id = api.get_claim("CLM-1003")["thread_id"]
    assert saver.get({"configurable": {"thread_id": thread_id}})


def test_the_agent_cant_tell_a_copy_from_another_claim(backend, evaluated):
    assert api.get_claim(DECLINED)["evaluation_id"] == 1
    read = cast(Any, tools.get_claim).func
    copy = read(SimpleNamespace(state={"claim_id": DECLINED}))
    assert set(copy) == set(read(SimpleNamespace(state={"claim_id": "CLM-1001"})))
    assert not [name for name in copy if "evaluation" in name]


@pytest.mark.parametrize(
    ("path", "chosen"),
    [
        ("/dispatches", {}),
        ("/evaluations", {"claim_set": "held_out", "tiny": True}),
    ],
)
def test_only_one_run_of_either_kind(backend, path, chosen):
    app = service.create_app(claim_agent(ClaimStub(actions={})))
    with app.state.desk.running:
        refused = TestClient(app).post(path, json={"agents": 3, **chosen})
    assert refused.status_code == 409
    assert backend.get("/api/evaluations").json() == []
