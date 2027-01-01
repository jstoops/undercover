"""The agent's AgentCore app: its payloads, its key, and its work in the background."""

import threading

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from agent import api, background, dispatcher, entrypoint, improver_api
from agent.harness import ClaimAgent
from agent.improver import Improver
from agent.tests.stubs import (
    AgentClient,
    calls,
    claim_agent,
    decision,
    script,
    work_claim,
)
from backend.tests.stubs import (
    API_KEY,
    start_dispatch,
    start_evaluation,
    start_round,
)

DISPATCH = {"operation": "work_run", "run_id": 1}
CARRY_ON = {"operation": "carry_round_on", "round_id": 1, "proposal_id": 1}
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
    start_dispatch()
    assert agent.ping() == "Healthy"
    assert agent.ask(DISPATCH).json() == {"accepted": True}
    assert started.wait(10)
    assert agent.ping() == "HealthyBusy"
    release.set()
    agent.wait()
    assert agent.ping() == "Healthy"
    assert current(backend)["status"] == "finished"


def test_a_resume_and_a_dispatch_go_beside_each_other(backend, busy, monkeypatch):
    started, release = busy
    claims = claim_agent(script(calls("record_decision", HELD, "1")))
    work_claim("CLM-1003", claims)
    resumed = []

    def work(self, claim, run):
        resumed.append(claim["claim_id"])
        assert release.wait(10)

    monkeypatch.setattr(ClaimAgent, "work", work)
    answered = {"claim_id": "CLM-1003"}
    monkeypatch.setattr(ClaimAgent, "take_answer", lambda self, _: answered)
    resume = {"operation": "resume_claim", "claim_id": "CLM-1003"}
    agent = AgentClient(claims)
    start_dispatch()
    for asked in (resume, DISPATCH, resume):
        assert agent.ask(asked).json() == {"accepted": True}
    assert started.wait(10)
    release.set()
    agent.wait()
    assert resumed == ["CLM-1003", "CLM-1003"]


def test_what_the_agent_refuses(backend, agent):
    """It works only what the app has going, by the app's own record."""
    start_dispatch()
    backend.post("/api/runs/1/finish")
    start_round()
    refusals = {
        "Run 1 is finished": DISPATCH,
        "Run 9 not found": DISPATCH | {"run_id": 9},
        "Proposal 1 has no review to carry on from": CARRY_ON,
    }
    for why, asked in refusals.items():
        assert agent.ask(asked).json() == {"refused": why}
    backend.post("/api/rounds/1/stop")
    for asked in (CARRY_ON, {"operation": "work_round", "round_id": 1}):
        assert agent.ask(asked).json() == {"refused": "Round 1 is stopped"}


def test_work_that_breaks_off_stops_only_itself(backend, agent, monkeypatch):
    def broken(run, claims):
        raise RuntimeError("The dispatcher broke")

    monkeypatch.setattr(dispatcher, "work_run", broken)
    start_dispatch()
    start_evaluation()
    assert agent.ask(DISPATCH).json() == {"accepted": True}
    agent.wait()
    assert agent.ping() == "Healthy"
    run = current(backend)
    assert (run["status"], run["why_stopped"]) == (
        "stopped",
        "The work broke off: RuntimeError",
    )
    assert backend.get("/api/evaluations/2").json()["status"] == "running"


def test_a_failure_that_cant_be_recorded_still_ends_the_task(
    backend, agent, monkeypatch, caplog
):
    def away(*_):
        raise RuntimeError("The app is away")

    start_dispatch()
    monkeypatch.setattr(dispatcher, "work_run", away)
    monkeypatch.setattr(api, "fail_run", away)
    agent.ask(DISPATCH)
    agent.wait()
    assert agent.ping() == "Healthy"
    assert "The app couldn't be told that it ended" in caplog.text


@pytest.mark.parametrize("kind", ["run", "round"])
def test_the_app_is_told_every_minute_of_a_run_and_a_round(
    backend, agent, monkeypatch, kind
):
    told = threading.Event()

    def keep(number):
        told.set()

    def work(*_):
        assert told.wait(10)

    monkeypatch.setattr(background, "EVERY", 0.01)
    if kind == "run":
        start_dispatch()
        monkeypatch.setattr(api, "keep_run", keep)
        monkeypatch.setattr(dispatcher, "work_run", work)
        agent.ask(DISPATCH)
    else:
        start_round()
        monkeypatch.setattr(improver_api, "keep_round", keep)
        monkeypatch.setattr(Improver, "begin", work)
        agent.ask({"operation": "work_round", "round_id": 1})
    agent.wait()
    assert told.is_set()


@pytest.mark.parametrize(
    ("payload", "said"),
    [
        ({"operation": "dance"}, "'dance'"),
        ({}, "operation"),
        ({"operation": "work_run"}, "run_id: Field required"),
        (DISPATCH | {"run_id": "many"}, "run_id: Input should be a valid integer"),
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
    start_dispatch()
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
    start_dispatch()
    agent = AgentClient(claim_agent(script()))
    with agent:
        if working:
            agent.ask(DISPATCH)
            assert started.wait(10)
    assert left == ([0] if working else [])
