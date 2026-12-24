"""An agent stopped partway carries on: two claim agents share one checkpointer."""

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from agent import api, harness
from agent.tests.stubs import calls, claim_agent, decision, script, work_claim


@pytest.fixture
def saver():
    return InMemorySaver()


def claim(backend, claim_id):
    return backend.get(f"/api/claims/{claim_id}").json()


def names(backend, claim_id, kind="tool_call"):
    steps = backend.get(f"/api/claims/{claim_id}/steps").json()
    return [step["name"] for step in steps if step["kind"] == kind]


def look(claim_id):
    return calls("get_claim", {"claim_id": claim_id}, "look")


def decide(claim_id, kind="approve", payout=420):
    return calls("decide_claim", decision(claim_id, kind, payout), "decide")


class StopsAfter:
    """Lets the script's replies through, then stops the agent as Ctrl-C does."""

    def __iter__(self):
        return self

    def __init__(self, *replies):
        self.replies = list(replies)

    def __next__(self):
        if not self.replies:
            raise KeyboardInterrupt
        return self.replies.pop(0)


def stop(claim_id, saver, *replies):
    """Work a claim until the agent is stopped, after the replies."""
    model = script()
    model.messages = StopsAfter(*replies)
    with pytest.raises(KeyboardInterrupt):
        work_claim(claim_id, claim_agent(model, saver))


def test_carries_on_from_the_last_step(backend, saver):
    stop("CLM-1001", saver, look("CLM-1001"))
    before = claim(backend, "CLM-1001")
    assert before["status"] == "in_progress"
    model = script(decide("CLM-1001"))
    line = work_claim("CLM-1001", claim_agent(model, saver))
    assert line == "CLM-1001: approve $420.00, paid"
    after = claim(backend, "CLM-1001")
    assert after["thread_id"] == before["thread_id"]
    assert after["failures"] == 0
    assert names(backend, "CLM-1001") == ["get_claim", "decide_claim", "pay_claim"]
    assert "Rome" in model.seen[0][-1].text


@pytest.mark.parametrize("name", ["decide_claim", "pay_claim"])
def test_a_step_the_backend_saved_is_not_done_twice(backend, saver, monkeypatch, name):
    """Stopped once the backend has the decision or payment, and the graph hasn't."""
    real_add_step = api.add_step

    def add_step(claim_id, step):
        if (step["kind"], step["name"]) == ("tool_result", name):
            raise KeyboardInterrupt
        real_add_step(claim_id, step)

    monkeypatch.setattr(api, "add_step", add_step)
    with pytest.raises(KeyboardInterrupt):
        work_claim("CLM-1001", claim_agent(script(decide("CLM-1001")), saver))
    before = claim(backend, "CLM-1001")
    assert before["decision"]
    assert bool(before["payment"]) == (name == "pay_claim")
    monkeypatch.setattr(api, "add_step", real_add_step)
    work_claim("CLM-1001", claim_agent(script(), saver))
    after = claim(backend, "CLM-1001")
    assert after["status"] == "decided"
    assert after["decision"] == before["decision"]
    assert after["payment"]["amount"] == 420


def test_a_sign_off_counts_when_the_wait_for_it_was_never_saved(
    backend, saver, monkeypatch
):
    def killed(value):
        raise KeyboardInterrupt

    agent = claim_agent(script(decide("CLM-1003", payout=3750)), saver)
    with monkeypatch.context() as patched:
        patched.setattr(harness, "interrupt", killed)
        with pytest.raises(KeyboardInterrupt):
            work_claim("CLM-1003", agent)
    backend.post("/api/claims/CLM-1003/sign-off", json={"handler_id": "HND-01"})
    paid = work_claim("CLM-1003", claim_agent(script(), saver))
    assert paid == "CLM-1003: approve $3,750.00, paid"


def test_a_claim_stopped_before_its_first_step_starts_on_its_thread(backend, saver):
    api.start_claim("CLM-1001", "the-thread")
    agent = claim_agent(script(decide("CLM-1001")), saver)
    assert work_claim("CLM-1001", agent) == "CLM-1001: approve $420.00, paid"
    record = claim(backend, "CLM-1001")
    assert (record["thread_id"], record["failures"]) == ("the-thread", 0)


def test_naming_a_claim_leaves_other_stopped_claims_alone(backend, saver):
    for claim_id in ("CLM-1001", "CLM-1002"):
        stop(claim_id, saver)
    work_claim("CLM-1001", claim_agent(script(decide("CLM-1001")), saver))
    assert claim(backend, "CLM-1001")["status"] == "decided"
    assert claim(backend, "CLM-1002")["status"] == "in_progress"
