"""The app keeps one piece of work going, and takes back what the agent didn't take."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.pool import QueuePool

from backend import agent_service
from backend.db import engine, timestamp
from backend.tables import rounds, runs
from backend.tests.stubs import start_dispatch, start_evaluation, start_round

EVALUATION = {"agents": 5, "claim_set": "held_out", "tiny": True}
STARTS = {
    "dispatch": ("/api/agent/dispatches", {"agents": 3}),
    "evaluation": ("/api/agent/evaluations", EVALUATION),
    "round": ("/api/agent/rounds", {}),
}
CHANGE = {
    "kind": "change",
    "instructions": "Be fair.",
    "model": "openai/gpt-6-luna",
    "effort": "low",
    "reason": "It is unfair.",
}
RECIPE = {"kind": "recipe", "recipe": "Rest.", "reason": "It is tired."}
WENT_QUIET = "The agent stopped answering"


def start(client, kind):
    path, body = STARTS[kind]
    return client.post(path, json=body)


def dispatch(client):
    return client.get("/api/dispatches/current").json()


def evaluation(client):
    return client.get("/api/evaluations").json()[0]


def newest_round(client):
    return client.get("/api/rounds").json()[0]


def versions(client):
    return [version["version"] for version in client.get("/api/versions").json()]


def propose(client, asked=CHANGE):
    made = client.post("/api/rounds/1/proposals", json=asked)
    return made.json()["proposal_id"]


def approve(client, proposal_id):
    path = "/api/agent/rounds/1/approval"
    return client.post(path, json={"proposal_id": proposal_id})


def reject(client, proposal_id, reason="No."):
    given = {"proposal_id": proposal_id, "reason": reason}
    return client.post("/api/agent/rounds/1/rejection", json=given)


def last_heard(ago, table=runs):
    """Have the agent last heard from this long ago, on every run or round."""
    with engine().begin() as db:
        then = timestamp(datetime.now(UTC) - ago)
        db.execute(update(table).values(heard_at=then))


class Agent:
    """A stand-in for the agent, which answers as it is told and notes each payload."""

    def __init__(self, answer=None):
        self.asked, self.answer = [], answer or (lambda payload: {"accepted": True})

    def handle(self, request):
        payload = json.loads(request.content)
        self.asked.append(payload)
        answer = self.answer(payload)
        if isinstance(answer, httpx.Response):
            return answer
        return httpx.Response(200, json=answer)


@pytest.fixture
def agent(client, monkeypatch):
    made = Agent()
    stub = httpx.Client(transport=httpx.MockTransport(made.handle))
    monkeypatch.setattr(agent_service, "client", stub)
    return made


def away(_):
    raise httpx.ConnectError("Nobody is listening")


def slow(_):
    raise httpx.ReadTimeout("No answer in time")


NOT_TAKEN = [
    (lambda _: {"refused": "I can't"}, 409, "I can't"),
    (away, 503, "The agent isn't running"),
    (lambda _: httpx.Response(500), 502, "The agent couldn't start the work"),
]


def test_each_start_is_recorded_before_the_agent_is_asked(client, agent):
    seen = []
    agent.answer = lambda _: seen.append(dispatch(client)) or {"accepted": True}
    started = start(client, "dispatch")
    assert (started.status_code, started.json()) == (202, {"agents": 3})
    assert (seen[0]["run_id"], seen[0]["status"]) == (1, "running")
    assert (seen[0]["agents"], len(seen[0]["claims"])) == (3, 26)
    client.post("/api/runs/1/finish")
    assert start(client, "evaluation").json() == EVALUATION
    shown = evaluation(client)
    assert (shown["claim_set"], shown["claim_count"]) == ("held_out", 5)
    client.post("/api/evaluations/2/finish")
    assert start(client, "round").json()["name"] == "Dana Whitfield"
    assert newest_round(client)["started_by"] == "Dana Whitfield"
    first = propose(client)
    assert reject(client, first).status_code == 202
    brief = client.get("/api/rounds/1/brief").json()
    given = {"proposal_id": first, "approved": False, "reason": "No."}
    assert (brief["status"], brief["review"]) == ("open", given)
    second = propose(client)
    assert approve(client, second).status_code == 202
    brief = client.get("/api/rounds/1/brief").json()
    assert brief["review"] == {"proposal_id": second, "approved": True, "reason": None}
    carried = {"operation": "carry_round_on", "round_id": 1}
    assert agent.asked == [
        {"operation": "work_run", "run_id": 1},
        {"operation": "work_run", "run_id": 2},
        {"operation": "work_round", "round_id": 1},
        carried | {"proposal_id": first},
        carried | {"proposal_id": second},
    ]


@pytest.mark.parametrize("kind", STARTS)
@pytest.mark.parametrize(
    ("begin", "name"),
    [
        (start_dispatch, "Dispatch 1"),
        (start_evaluation, "Evaluation 1"),
        (start_round, "Round 1"),
    ],
)
def test_a_second_start_is_refused_while_something_is_going(
    client, agent, begin, name, kind
):
    begin()
    refused = start(client, kind)
    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        f"{name} is running. Try again once it ends",
    )
    assert agent.asked == []


def test_a_dispatch_may_start_while_a_proposal_waits_and_holds_off_its_review(
    client, agent
):
    start_round()
    waiting = propose(client)
    assert start(client, "dispatch").status_code == 202
    for answered in (approve(client, waiting), reject(client, waiting)):
        assert answered.json()["detail"] == (
            "Dispatch 1 is running. Try again once it ends"
        )
    assert newest_round(client)["stage"] == "change_waiting"
    client.post("/api/runs/1/finish")
    still_open = start(client, "round")
    assert (still_open.status_code, still_open.json()["detail"]) == (
        409,
        "Round 1 is still open",
    )
    assert approve(client, waiting).status_code == 202
    assert start(client, "dispatch").status_code == 409


def test_of_two_starts_at_once_one_goes_through(client, agent):
    for run_id in range(1, 9):
        with ThreadPoolExecutor(2) as pool:
            both = [pool.submit(start, client, "dispatch") for _ in range(2)]
        assert sorted(one.result().status_code for one in both) == [202, 409]
        assert dispatch(client)["run_id"] == run_id
        client.post(f"/api/runs/{run_id}/finish")
    assert len(agent.asked) == 8


def test_work_that_went_quiet_is_stopped_by_the_next_start(client, agent):
    start_dispatch()
    last_heard(timedelta(minutes=4, seconds=50))
    assert start(client, "dispatch").status_code == 409
    last_heard(timedelta(minutes=5, seconds=10))
    client.post("/api/runs/1/heard")
    assert start(client, "dispatch").status_code == 409
    last_heard(timedelta(minutes=5, seconds=10))
    assert start(client, "dispatch").status_code == 202
    quiet = client.get("/api/runs/1").json()
    assert (quiet["status"], quiet["why_stopped"]) == ("stopped", WENT_QUIET)
    assert dispatch(client)["run_id"] == 2
    # A word from the quiet agent, after all, doesn't bring its run back.
    client.post("/api/runs/1/heard")
    assert client.get("/api/runs/1").json()["status"] == "stopped"


def test_a_round_is_heard_from_for_its_evaluation(client, agent):
    start_round()
    run = client.post("/api/rounds/1/evaluations").json()
    last_heard(timedelta(hours=1))
    assert start(client, "dispatch").json()["detail"].startswith("Round 1 is running")
    assert evaluation(client)["status"] == "running"
    last_heard(timedelta(minutes=5, seconds=10), rounds)
    client.post("/api/rounds/1/heard")
    assert start(client, "dispatch").status_code == 409
    last_heard(timedelta(minutes=5, seconds=10), rounds)
    assert start(client, "dispatch").status_code == 202
    stopped = newest_round(client)
    assert (stopped["stage"], stopped["why_stopped"]) == ("stopped", WENT_QUIET)
    left = evaluation(client)
    assert (left["run_id"], left["status"], left["why_stopped"]) == (
        run["run_id"],
        "stopped",
        WENT_QUIET,
    )


def test_a_review_restarts_a_rounds_five_minutes(client, agent):
    start_round()
    waiting = propose(client)
    last_heard(timedelta(hours=8), rounds)
    assert approve(client, waiting).status_code == 202
    assert start(client, "dispatch").status_code == 409


@pytest.mark.parametrize(("answer", "status", "why"), NOT_TAKEN)
def test_a_start_the_agent_didnt_take_is_stopped(client, agent, answer, status, why):
    agent.answer = answer
    for kind in STARTS:
        refused = start(client, kind)
        assert (refused.status_code, refused.json()["detail"]) == (status, why)
    for ended in (dispatch(client), evaluation(client)):
        assert (ended["status"], ended["why_stopped"]) == ("stopped", why)
    ended = newest_round(client)
    assert (ended["stage"], ended["why_stopped"]) == ("stopped", why)
    agent.answer = lambda _: {"accepted": True}
    assert start(client, "dispatch").status_code == 202


@pytest.mark.parametrize(("answer", "status", "why"), NOT_TAKEN)
def test_a_review_the_agent_didnt_take_is_cleared(client, agent, answer, status, why):
    start_round()
    waiting = propose(client)
    before = newest_round(client)
    agent.answer = answer
    for refused in (approve(client, waiting), reject(client, waiting)):
        assert (refused.status_code, refused.json()["detail"]) == (status, why)
        assert newest_round(client) == before
        assert versions(client) == [1]
        assert client.get("/api/rounds/1/brief").json()["review"] is None
    agent.answer = lambda _: {"accepted": True}
    assert approve(client, waiting).status_code == 202
    assert (newest_round(client)["version"], versions(client)) == (2, [2, 1])


def test_an_approved_recipe_the_agent_didnt_take_is_taken_back(client, agent):
    start_round()
    waiting = propose(client, RECIPE)
    agent.answer = away
    assert approve(client, waiting).status_code == 503
    assert newest_round(client)["stage"] == "recipe_waiting"
    assert len(client.get("/api/recipes").json()) == 1
    agent.answer = lambda _: {"accepted": True}
    assert approve(client, waiting).status_code == 202
    assert len(client.get("/api/recipes").json()) == 2


def test_a_timeout_changes_nothing(client, agent):
    agent.answer = slow
    for kind, record in (("dispatch", dispatch), ("evaluation", evaluation)):
        lost = start(client, kind)
        assert (lost.status_code, "Reload the page" in lost.text) == (504, True)
        run = record(client)
        assert run["status"] == "running"
        client.post(f"/api/runs/{run['run_id']}/failure", json={"why": "Enough"})
    assert start(client, "round").status_code == 504
    assert newest_round(client)["stage"] == "first_evaluations"
    assert approve(client, propose(client)).status_code == 504
    assert (newest_round(client)["version"], versions(client)) == (2, [2, 1])


def test_no_connection_is_held_while_the_agent_is_asked(client, agent):
    held, pool = [], engine().pool
    assert isinstance(pool, QueuePool)

    def refuse(_):
        held.append(pool.checkedout())
        return {"refused": "I can't"}

    agent.answer = refuse
    for kind in STARTS:
        start(client, kind)
    start_round()
    waiting = client.post("/api/rounds/2/proposals", json=CHANGE).json()
    given = {"proposal_id": waiting["proposal_id"]}
    client.post("/api/agent/rounds/2/approval", json=given)
    assert held == [0, 0, 0, 0]


def test_nothing_is_taken_back_once_the_record_has_moved_on(client, agent):
    def finish(payload):
        client.post(f"/api/runs/{payload['run_id']}/finish")
        return {"refused": "I can't"}

    def stop_round(payload):
        client.post("/api/rounds/1/stop")
        return {"refused": "I can't"}

    agent.answer = finish
    assert start(client, "dispatch").status_code == 409
    assert dispatch(client)["status"] == "finished"
    start_round()
    waiting = propose(client)
    agent.answer = stop_round
    assert approve(client, waiting).json()["detail"] == "I can't"
    ended = newest_round(client)
    assert (ended["stage"], ended["why_stopped"]) == (
        "stopped",
        "Stopped by Dana Whitfield",
    )
    assert versions(client) == [2, 1]
    client.post("/api/rounds/1/stop")
    agent.answer = lambda _: client.post("/api/rounds/2/stop") and {"refused": "No"}
    assert start(client, "round").status_code == 409
    assert newest_round(client)["why_stopped"] == "Stopped by Dana Whitfield"


def test_a_failure_stops_only_its_own_work(client):
    start_dispatch()
    start_round()
    evaluated = client.post("/api/rounds/1/evaluations").json()["run_id"]
    client.post("/api/runs/1/failure", json={"why": "Boom"})
    assert (dispatch(client)["status"], dispatch(client)["why_stopped"]) == (
        "stopped",
        "Boom",
    )
    assert evaluation(client)["status"] == "running"
    assert client.post("/api/runs/1/failure", json={"why": "x"}).status_code == 409
    client.post("/api/rounds/1/failure", json={"why": "Bang"})
    assert newest_round(client)["why_stopped"] == "Bang"
    stopped = evaluation(client)
    assert (stopped["run_id"], stopped["why_stopped"]) == (evaluated, "Bang")


def test_a_failure_leaves_a_round_that_waits_for_a_handler(client):
    start_round()
    propose(client)
    client.post("/api/rounds/1/failure", json={"why": "Boom"})
    assert newest_round(client)["stage"] == "change_waiting"
