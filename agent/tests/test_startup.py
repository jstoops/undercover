"""The agent gets ready once, on its first request, and never as it is imported."""

import os
import random
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from multiprocessing import get_context
from typing import Any

import pytest

from agent import api, harness, startup
from agent.entrypoint import create_app
from agent.tests.stubs import AgentClient, claim_agent, script

HEALTH = {"operation": "health"}
CREDENTIALS = ("OPENROUTER_API_KEY", "UNDERCOVER_API_KEY", "DATABASE_URL")
SECRETS = (*CREDENTIALS, "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")
IMPORTS = f"""
import os, socket, threading

def connect(*_):
    raise AssertionError("It opened a connection")

class Watched(type(os.environ)):
    def __getitem__(self, name):
        assert name not in {SECRETS}, f"It read {{name}}"
        return super().__getitem__(name)

socket.socket.connect = connect
os.environ.__class__ = Watched
import runtime.main
assert threading.active_count() == 1, threading.enumerate()
"""


def test_importing_the_agent_opens_nothing():
    """In a process of its own, as each session starts on Runtime."""
    fresh = get_context("spawn").Process(target=exec, args=(IMPORTS,))
    fresh.start()
    fresh.join(60)
    assert fresh.exitcode == 0


@pytest.fixture
def identity(monkeypatch):
    """AgentCore Runtime's settings, and a stand-in for Identity."""
    fetched = []

    def requires_api_key(*, provider_name):
        def decorate(function):
            def given():
                fetched.append(provider_name)
                return function(api_key=f"the value of {provider_name}")

            return given

        return decorate

    for name in CREDENTIALS:
        # Set first, so the test's end puts back what the agent writes over.
        monkeypatch.setenv(name, "")
        monkeypatch.setenv(f"AGENTCORE_CREDENTIAL_{name}_NAME", f"provider-{name}")
    monkeypatch.setattr(startup, "requires_api_key", requires_api_key)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "")
    monkeypatch.delenv("AWS_DEFAULT_REGION")
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    monkeypatch.setattr(startup, "stop_everything", lambda why: None)
    return fetched


def test_the_first_request_on_runtime_fetches_each_credential_once(identity):
    agent = AgentClient(claim_agent(script()))
    from_the_snapshot = random.getstate()
    assert identity == []
    # No request needs the key on Runtime.
    assert agent.ask(HEALTH, {}).json() == {"healthy": True}
    assert sorted(identity) == sorted(f"provider-{name}" for name in CREDENTIALS)
    for name in CREDENTIALS:
        assert os.environ[name] == f"the value of provider-{name}"
    assert os.environ["AWS_DEFAULT_REGION"] == "us-west-2"
    assert random.getstate() != from_the_snapshot
    wrong = agent.ask({"operation": "start_dispatch"}, {})
    assert wrong.status_code == 400
    assert len(identity) == 3


def test_a_region_that_is_set_is_kept(identity, monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-1")
    AgentClient(claim_agent(script())).ask(HEALTH)
    assert os.environ["AWS_DEFAULT_REGION"] == "eu-west-1"


def test_two_first_requests_get_ready_once(backend):
    opened, both = [], threading.Barrier(2)

    @contextmanager
    def open_agent():
        opened.append(True)
        yield claim_agent(script())

    agent = AgentClient(app=create_app(open_agent))

    def first(_):
        both.wait(10)
        return agent.ask(HEALTH).json()

    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(first, range(2))) == [{"healthy": True}] * 2
    assert opened == [True]


def test_getting_ready_is_tried_again_after_it_fails(backend, monkeypatch):
    opened, closed, real = [], [], api.stop_runs

    @contextmanager
    def open_agent():
        opened.append(True)
        try:
            yield claim_agent(script())
        finally:
            closed.append(True)

    def away(why):
        raise RuntimeError("The app is away")

    agent = AgentClient(app=create_app(open_agent))
    monkeypatch.setattr(api, "stop_runs", away)
    failed = agent.ask(HEALTH)
    assert (failed.status_code, failed.json()) == (500, {"error": "The app is away"})
    assert (len(opened), len(closed)) == (1, 1)
    monkeypatch.setattr(api, "stop_runs", real)
    assert agent.ask(HEALTH).json() == {"healthy": True}
    assert (len(opened), len(closed)) == (2, 1)


def test_the_pool_is_let_go_as_the_app_ends(backend):
    closed = []

    @contextmanager
    def open_agent():
        yield claim_agent(script())
        closed.append(True)

    with AgentClient(app=create_app(open_agent)) as agent:
        agent.ask(HEALTH)
        assert closed == []
    assert closed == [True]


def test_what_was_left_running_is_stopped_on_the_first_request(backend):
    api.start_dispatch(3)
    api.start_claim("CLM-1001", "the-thread")
    api.start_work("CLM-1001", 1)
    AgentClient(claim_agent(script())).ask(HEALTH)
    run = backend.get("/api/dispatches/current").json()
    assert (run["status"], run["why_stopped"]) == ("stopped", "The agent was restarted")
    stopped = api.get_claim("CLM-1001")
    assert (stopped["status"], stopped["failures"]) == ("in_progress", 0)


def test_the_pool_prepares_no_statements(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://nowhere.test/postgres")
    pool: Any = harness.connection_pool()
    assert pool.kwargs["prepare_threshold"] is None
