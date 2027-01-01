"""The agent's AgentCore app: its payloads, its key, and its work in the background."""

import threading

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from agent import api, dispatcher, entrypoint
from agent.tests.stubs import (
    AgentClient,
    calls,
    claim_agent,
    decision,
    script,
    work_claim,
)
from backend.tests.stubs import API_KEY

DISPATCH = {"operation": "start_dispatch", "agents": 3}
EVALUATION = {"agents": 3, "claim_set": "held_out", "tiny": True}
EVALUATION |= {"operation": "start_evaluation"}
HEALTH = {"operation": "health"}
HELD = decision("approve", 3750)


def current(backend):
    return backend.get("/api/dispatches/current").json()


@pytest.fixture
def agent(backend):
    return AgentClient(claim_agent(script()))


@pytest.fixture
def busy(monkeypatch):
    """Have each run wait, once it has started, to be let go."""
    started, release = threading.Event(), threading.Event()

    def work_run(run, claims):
        started.set()
        assert release.wait(10)
        api.finish_run(run)

    monkeypatch.setattr(dispatcher, "work_run", work_run)
    yield started, release
    release.set()


def test_the_ping_is_busy_while_work_is_going(backend, agent, busy):
    started, release = busy
    assert agent.ping() == "Healthy"
    assert agent.ask(DISPATCH).json() == {"accepted": True}
    assert started.wait(10)
    assert agent.ping() == "HealthyBusy"
    for asked in (DISPATCH, EVALUATION):
        assert agent.ask(asked).json() == {
            "refused": "A dispatch is running. Try again once it ends"
        }
    release.set()
    agent.wait()
    assert agent.ping() == "Healthy"
    run = current(backend)
    assert (run["run_id"], run["agents"], run["status"]) == (1, 3, "finished")
    assert (run["version"], run["model"]) == (1, "openai/gpt-6-luna")
    assert backend.get("/api/evaluations").json() == []
    assert agent.ask(DISPATCH).json() == {"accepted": True}


def test_work_that_breaks_off_is_stopped_and_more_can_start(
    backend, agent, monkeypatch
):
    def broken(run, claims):
        raise RuntimeError("The dispatcher broke")

    monkeypatch.setattr(dispatcher, "work_run", broken)
    assert agent.ask(DISPATCH).json() == {"accepted": True}
    agent.wait()
    assert agent.ping() == "Healthy"
    run = current(backend)
    assert (run["status"], run["why_stopped"]) == (
        "stopped",
        "The work broke off: RuntimeError",
    )
    assert agent.ask(DISPATCH).json() == {"accepted": True}


def test_a_failure_that_cant_be_recorded_still_ends_the_task(
    agent, monkeypatch, caplog
):
    def away(*_):
        raise RuntimeError("The app is away")

    agent.ask(HEALTH)
    monkeypatch.setattr(api, "start_dispatch", away)
    monkeypatch.setattr(api, "stop_runs", away)
    agent.ask(DISPATCH)
    agent.wait()
    assert agent.ping() == "Healthy"
    assert "The app couldn't be told that it ended" in caplog.text


@pytest.mark.parametrize(
    ("payload", "said"),
    [
        ({"operation": "dance"}, "'dance'"),
        ({}, "operation"),
        ({"operation": "start_dispatch"}, "agents: Field required"),
        (DISPATCH | {"agents": "many"}, "agents: Input should be a valid integer"),
        (DISPATCH | {"tiny": True}, "tiny: Extra inputs are not permitted"),
        ([DISPATCH], "valid dictionary"),
        ("health", "valid dictionary"),
    ],
)
def test_a_payload_that_makes_no_sense_gets_a_400(agent, payload, said):
    answer = agent.ask(payload)
    assert answer.status_code == 400
    assert said in answer.json()["error"]


def test_a_caller_needs_the_key_except_for_a_health_check(backend, agent):
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": API_KEY}):
        refused = agent.ask(DISPATCH, headers)
        assert (refused.status_code, refused.json()) == (
            401,
            {"error": "This needs the agent's key"},
        )
    assert agent.ask([DISPATCH], {}).status_code == 401
    assert current(backend) is None
    assert agent.ask(HEALTH, {}).json() == {"healthy": True}


def test_no_key_of_our_own_lets_nobody_in(agent, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_API_KEY", "")
    answer = agent.ask(DISPATCH, {"Authorization": "Bearer "})
    assert answer.status_code == 500
    assert "UNDERCOVER_API_KEY is missing" in answer.json()["error"]


def test_a_resume_is_refused_for_a_claim_that_isnt_paused(agent):
    asked = {"operation": "resume_claim", "claim_id": "CLM-1003"}
    assert agent.ask(asked).json() == {"refused": "Claim CLM-1003 isn't paused"}


def test_a_resume_goes_beside_a_dispatch(backend, busy):
    started, release = busy
    saver, reply = InMemorySaver(), calls("record_decision", HELD, "decide")
    work_claim("CLM-1003", claim_agent(script(reply), saver))
    agent = AgentClient(claim_agent(script(), saver))
    agent.ask(DISPATCH)
    assert started.wait(10)
    assert backend.post("/api/claims/CLM-1003/sign-off").status_code == 200
    asked = {"operation": "resume_claim", "claim_id": "CLM-1003"}
    assert agent.ask(asked).json() == {"accepted": True}
    release.set()
    agent.wait()
    assert current(backend)["status"] == "finished"


@pytest.mark.parametrize("working", [True, False])
def test_the_process_leaves_at_once_if_work_is_going(
    backend, busy, monkeypatch, working
):
    left = []
    monkeypatch.setattr(entrypoint.os, "_exit", left.append)
    started, _ = busy
    agent = AgentClient(claim_agent(script()))
    with agent:
        if working:
            agent.ask(DISPATCH)
            assert started.wait(10)
    assert left == ([0] if working else [])
