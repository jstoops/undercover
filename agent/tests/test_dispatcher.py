"""The dispatcher on the real backend and the real claim agent, with a stub model."""

import threading
from dataclasses import replace
from typing import Any

import httpx
import pytest
from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import select, update

from agent import api, dispatcher
from agent.tests.stubs import ClaimStub, Trace, claim_agent, work_claim
from backend.db import engine
from backend.tables import claims, work

BOOM = RuntimeError("The model broke")
LIMITED, SLOW = ModelRateLimitError("Slow down"), ModelTimeoutError("Timed out")
APPROVE, DECLINE = ("approve", 420), ("decline", 0)


@pytest.fixture
def queue(backend):
    """Leave only the first claims waiting, so a dispatch works just those."""

    def keep(count):
        kept = [f"CLM-{1001 + n}" for n in range(count)]
        others = update(claims).where(claims.c.claim_id.not_in(kept))
        with engine().begin() as db:
            db.execute(others.values(status="left_for_handler"))
        return kept

    return keep


def dispatch(claim_agent, agents=3):
    """Run one dispatch to its end, and return it as the backend has it."""
    run = api.start_dispatch(agents, "stub", "low")
    dispatcher.work_run(run, claim_agent)
    return api.get_run(run["run_id"])


def claim(claim_id="CLM-1001"):
    return api.get_claim(claim_id)


class Watched:
    """Counts the claims being worked at once, holding the first until N are."""

    def __init__(self, claims, agents):
        self.claims, self.agents = claims, agents
        self.lock, self.reached = threading.Lock(), threading.Event()
        self.now = self.peak = 0

    def run_claim(self, claim_id, run):
        with self.lock:
            self.now += 1
            self.peak = max(self.peak, self.now)
            if self.now == self.agents:
                self.reached.set()
        self.reached.wait(10)
        try:
            return self.claims.run_claim(claim_id, run)
        finally:
            with self.lock:
                self.now -= 1


@pytest.mark.parametrize("agents", [1, 3])
def test_never_more_than_n_at_once(queue, agents):
    model = ClaimStub(actions={c: [DECLINE] for c in queue(8)})
    watched = Watched(claim_agent(model), agents)
    run = dispatch(watched, agents)
    assert watched.peak == agents
    assert run["status"] == "finished"
    assert {c["status"] for c in run["claims"]} == {"decided"}


def test_claims_start_oldest_first_with_those_in_progress_among_them(queue):
    kept = queue(5)
    api.start_claim(kept[1], "the-thread")
    run = dispatch(claim_agent(ClaimStub(actions={c: [DECLINE] for c in kept})), 1)
    worked = [c["claim_id"] for c in run["claims"]]
    by_age = sorted(run["claims"], key=lambda c: (c["submitted_on"], c["claim_id"]))
    assert worked == [c["claim_id"] for c in by_age]
    started = [c["started_at"] for c in run["claims"]]
    assert started == sorted(started)
    assert claim(kept[1])["thread_id"] == "the-thread"


@pytest.mark.parametrize("error", [LIMITED, SLOW])
def test_a_rate_limit_or_timeout_carries_on_as_the_same_attempt(queue, error):
    queue(1)
    saver, threads = InMemorySaver(), []
    model = ClaimStub(actions={"CLM-1001": [error, error, APPROVE]})
    agent = claim_agent(model, saver)
    real_work = api.start_work

    def start_work(claim_id, run_id):
        threads.append(claim(claim_id)["thread_id"])
        return real_work(claim_id, run_id)

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(api, "start_work", start_work)
        dispatch(agent)
    assert (len(threads), len(set(threads))) == (3, 1)
    record = claim()
    assert (record["status"], record["failures"]) == ("decided", 0)
    assert record["payment"]["amount"] == 420


def test_a_claim_out_of_retries_waits_for_the_next_dispatch(queue, capsys):
    kept = queue(4)
    actions: dict[str, list[Any]] = {c: [DECLINE] for c in kept}
    actions["CLM-1001"] = [LIMITED] * dispatcher.TRIES + [APPROVE]
    agent = claim_agent(ClaimStub(actions=actions))
    run = dispatch(agent)
    assert run["status"] == "finished"
    assert "CLM-1001: left in progress, after ModelRateLimitError" in (
        capsys.readouterr().out
    )
    statuses = {c["claim_id"]: c["status"] for c in run["claims"]}
    assert statuses.pop("CLM-1001") == "in_progress"
    assert set(statuses.values()) == {"decided"}
    before = claim()
    again = dispatch(agent)
    assert [c["claim_id"] for c in again["claims"]] == ["CLM-1001"]
    after = claim()
    assert (after["status"], after["failures"]) == ("decided", 0)
    assert after["thread_id"] == before["thread_id"]


def test_a_failed_claim_is_tried_once_more_in_the_same_dispatch(queue, monkeypatch):
    queue(2)
    threads = []
    real_start = api.start_claim

    def start_claim(claim_id, thread_id):
        threads.append(thread_id)
        return real_start(claim_id, thread_id)

    monkeypatch.setattr(api, "start_claim", start_claim)
    actions = {"CLM-1001": [BOOM, APPROVE], "CLM-1002": [BOOM, BOOM]}
    dispatch(claim_agent(ClaimStub(actions=actions)))
    assert len(set(threads)) == 4
    first, second = claim("CLM-1001"), claim("CLM-1002")
    assert (first["status"], first["failures"]) == ("decided", 1)
    assert (second["status"], second["failures"]) == ("left_for_handler", 2)


def test_backend_calls_that_fail_on_one_claim_leave_the_others_alone(
    queue, monkeypatch
):
    kept = queue(4)
    real_call = api.call

    def call(method, path, body=None):
        if "CLM-1002" in path:
            raise httpx.ConnectError("The backend went away")
        return real_call(method, path, body)

    monkeypatch.setattr(api, "call", call)
    run = dispatch(claim_agent(ClaimStub(actions={c: [DECLINE] for c in kept})))
    assert run["status"] == "finished"
    statuses = {c["claim_id"]: c["status"] for c in run["claims"]}
    assert statuses.pop("CLM-1002") == "waiting"
    assert set(statuses.values()) == {"decided"}


def test_pays_what_was_signed_off_while_the_service_was_away(queue, backend):
    queue(1)
    agent = claim_agent(ClaimStub(actions={"CLM-1001": [("approve", 3750)]}))
    work_claim("CLM-1001", agent)
    backend.post("/api/claims/CLM-1001/sign-off", json={"handler_id": "HND-01"})
    run = dispatch(agent)
    assert [c["claim_id"] for c in run["claims"]] == ["CLM-1001"]
    assert claim()["payment"]["signed_off_by"] == "HND-01"


def test_skips_a_claim_that_is_being_resumed(queue, capsys):
    queue(1)
    api.start_claim("CLM-1001", "the-thread")
    agent = claim_agent(ClaimStub(actions={}))
    with agent.lock("CLM-1001"):
        run = dispatch(agent)
    assert run["status"] == "finished"
    assert "CLM-1001: already being worked, so skipped" in capsys.readouterr().out
    assert claim()["status"] == "in_progress"


def test_a_sign_off_waits_for_the_dispatch_to_let_go_and_pays_once(queue, backend):
    queue(1)
    agent = claim_agent(ClaimStub(actions={"CLM-1001": [("approve", 3750)]}))
    work_claim("CLM-1001", agent)
    backend.post("/api/claims/CLM-1001/sign-off", json={"handler_id": "HND-01"})
    resume = threading.Thread(target=agent.pay_signed_off, args=["CLM-1001"])
    with agent.lock("CLM-1001"):
        resume.start()
        resume.join(0.3)
        assert resume.is_alive()
        assert claim()["payment"] is None
    resume.join()
    dispatch(agent)
    agent.pay_signed_off("CLM-1001")
    steps = backend.get("/api/claims/CLM-1001/steps").json()
    paid = [s for s in steps if (s["kind"], s["name"]) == ("tool_result", "pay_claim")]
    assert len(paid) == 1
    assert claim()["payment"]["amount"] == 3750


def test_a_dispatch_with_nothing_to_work_finishes(queue):
    queue(0)
    run = dispatch(claim_agent(ClaimStub(actions={})))
    assert (run["status"], run["claims"], run["cost"]) == ("finished", [], 0)


def test_a_runs_cost_and_time_are_its_own(queue):
    queue(1)
    actions = [LIMITED] * dispatcher.TRIES + [BOOM, APPROVE]
    agent = claim_agent(ClaimStub(actions={"CLM-1001": actions}))
    first, second = dispatch(agent), dispatch(agent)
    assert first["cost"] == 0
    assert api.get_run(first["run_id"])["cost"] == 0
    assert second["cost"] == second["claims"][0]["cost"] == 0.001
    with engine().connect() as db:
        stretches = db.execute(select(work.c.run_id, work.c.seconds)).all()
    own = sum(seconds for run_id, seconds in stretches if run_id == second["run_id"])
    assert len(stretches) == dispatcher.TRIES + 2
    assert second["claims"][0]["seconds"] == pytest.approx(own)


def test_each_claim_is_traced_in_its_own_session_with_its_runs_tag(queue):
    kept, trace = queue(3), Trace()
    model = ClaimStub(actions={c: [DECLINE] for c in kept})
    run = dispatch(claim_agent(model, callbacks=[trace]))
    tag = [f"dispatch-{run['run_id']}"]
    assert trace.sessions == {f"{c}-{claim(c)['thread_id']}": tag for c in kept}


def test_each_claim_run_has_a_saver_of_its_own(queue):
    kept, made = queue(3), []
    agent = claim_agent(ClaimStub(actions={c: [DECLINE] for c in kept}))

    def new_saver():
        made.append(1)
        return agent.new_saver()

    dispatch(replace(agent, new_saver=new_saver))
    assert len(made) == 3
