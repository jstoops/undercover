"""An evaluation through the real service, dispatcher and backend, on a stub model."""

import json

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from agent import api, dispatcher, tools
from agent.tests.stubs import AgentClient, ClaimStub, Trace, claim_agent
from backend.tests.stubs import start_dispatch, start_evaluation

COPIES = [f"CLM-10010{n}" for n in range(1, 6)]
HELD, FAILS, DECLINED = COPIES[0], COPIES[1], COPIES[2]


@pytest.fixture
def evaluated(backend):
    """The held-out set's tiny claims, evaluated: one held, one that fails twice."""
    actions = {copy: [("decline", 0)] for copy in COPIES}
    actions |= {HELD: [("approve", 3750)], FAILS: [RuntimeError("Boom")] * 2}
    saver, trace = InMemorySaver(), Trace()
    claims = claim_agent(ClaimStub(actions=actions), saver, [trace])
    agent = AgentClient(claims)
    run = start_evaluation("held_out")
    taken = agent.ask({"operation": "work_run", "run_id": run["run_id"]})
    assert taken.json() == {"accepted": True}
    agent.wait()
    return saver, trace


def test_every_copy_is_worked_and_its_progress_cleared(backend, evaluated):
    saver, trace = evaluated
    [evaluation] = backend.get("/api/evaluations").json()
    assert (evaluation["status"], evaluation["model"]) == (
        "finished",
        "openai/gpt-6-luna",
    )
    assert (evaluation["effort"], evaluation["agents"]) == ("low", 5)
    assert (evaluation["claim_count"], evaluation["decided_count"]) == (5, 4)
    assert evaluation["cost"] > 0
    statuses = {copy: api.get_claim(copy)["status"] for copy in COPIES}
    assert (statuses[HELD], statuses[FAILS], statuses[DECLINED]) == (
        "waiting_for_sign_off",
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
    actions = {f"CLM-{n}": [("decline", 0)] for n in [*range(1001, 1026), 1901]}
    actions["CLM-1003"] = [("approve", 3750)]
    claims = claim_agent(ClaimStub(actions=actions), saver)
    dispatcher.work_run(start_dispatch(5), claims)
    thread_id = api.get_claim("CLM-1003")["thread_id"]
    assert saver.get({"configurable": {"thread_id": thread_id}})


def test_the_agent_cant_tell_a_copy_from_another_claim(backend, evaluated):
    assert api.get_claim(DECLINED)["evaluation_id"] == 1
    copy = json.loads(tools.claim_text(api.get_claim(DECLINED)))
    assert set(copy) == set(json.loads(tools.claim_text(api.get_claim("CLM-1001"))))
    assert not [name for name in copy if "evaluation" in name]
