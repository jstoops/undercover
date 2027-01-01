"""Whole rounds, through the real service, improver and backend, on stub models."""

import json
import re
import threading
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

import httpx
import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from agent import api, dispatcher, harness, improver
from agent.tests.stubs import AgentClient, ClaimStub, StubModel, Trace, calls, cut_off
from backend import agent_service, judge
from backend.db import engine
from backend.tables import handler_decisions
from backend.tests import stubs

LUNA = "openai/gpt-6-luna"
BETTER, WORSE = "Be fair. RIGHT=5", "Be quick. RIGHT=1"
FIRST_RIGHT = 3


def change(text=BETTER, model=LUNA, effort="low", call_id="change"):
    args = {"instructions": text, "model": model, "reasoning_effort": effort}
    return calls("propose_change", args | {"reason": "Fewer mistakes."}, call_id)


def recipe(text="1. Read.\n2. Think.", call_id="recipe"):
    given = {"recipe": text, "reason": "It worked."}
    return calls("propose_recipe", given, call_id)


def evaluate(call_id="evaluate"):
    return calls("run_evaluation", {}, call_id)


def without(call, name):
    [asked] = call.tool_calls
    args = {key: value for key, value in asked["args"].items() if key != name}
    return calls(asked["name"], args, asked["id"])


READ = calls("read_results", {}, "read")
DONE = AIMessage(content="The round is complete.")


class Answers(ClaimStub):
    """A claim agent that gets as many of an evaluation's claims right as it's told."""

    backend: Any
    known: dict[int, Any] = {}
    cost: float = 0.001

    def answer(self, claim_id):
        run_id, position = divmod(int(claim_id[4:]) - 100_000, 100)
        if run_id not in self.known:
            shown = self.backend.get(f"/api/evaluations/{run_id}").json()
            self.known[run_id] = shown["claims"]
        claim = self.known[run_id][position - 1]
        return position, (claim["handler_decision"], claim["handler_payout"])

    def _generate(self, messages, *args, **kwargs):
        told = re.search(r"RIGHT=(\d+)", messages[0].text)
        if not isinstance(messages[-1], ToolMessage):
            claim_id = re.findall(r"CLM-\d+", messages[-1].text)[0]
            position, right = self.answer(claim_id)
            wrong = ("refer", 0) if right[0] != "refer" else ("decline", 0)
            enough = position <= (int(told[1]) if told else FIRST_RIGHT)
            self.actions[claim_id] = [right if enough else wrong]
        result = super()._generate(messages, *args, **kwargs)
        for generation in result.generations:
            generation.message.response_metadata["token_usage"]["cost"] = self.cost
        return result


class ImproverStub(StubModel):
    """The improver's scripted model, which notes how its tools were bound."""

    bound: list[Any] = []

    def bind_tools(self, tools, **kwargs):
        self.bound.append(kwargs)
        return self


@dataclass
class World:
    """The service with the improver and claim agents on stubs, called as it is live."""

    backend: Any
    claims_model: Answers
    saver: InMemorySaver = field(default_factory=InMemorySaver)
    trace: Trace = field(default_factory=Trace)
    replies: Any = field(default_factory=list)
    seen: list[Any] = field(default_factory=list)
    bound: list[Any] = field(default_factory=list)

    @cached_property
    def client(self):
        return AgentClient(self.agent())

    def agent(self):
        def new_model(name, effort):
            if effort != "medium":
                return self.claims_model
            model = ImproverStub(messages=iter(self.replies))
            # Pydantic copies a list it is given, so these are shared afterwards.
            model.seen, model.bound = self.seen, self.bound
            return model

        return harness.ClaimAgent(
            new_model=new_model, new_saver=lambda: self.saver, callbacks=[self.trace]
        )

    def script(self, *replies):
        """Give the improver's next replies, however many stretches they take."""
        self.replies = iter(replies)

    def start(self, *replies):
        self.script(*replies)
        return self.backend.post("/api/agent/rounds")

    def rounds(self):
        return self.backend.get("/api/rounds").json()

    @property
    def round(self):
        return self.rounds()[0]

    def approve(self):
        waiting = self.round["waiting"]["proposal_id"]
        return self.answer("approval", {"proposal_id": waiting})

    def reject(self, reason):
        waiting = self.round["waiting"]["proposal_id"]
        return self.answer("rejection", {"proposal_id": waiting, "reason": reason})

    def answer(self, kind, body):
        round_id = self.round["round_id"]
        return self.backend.post(f"/api/agent/rounds/{round_id}/{kind}", json=body)

    def stop(self):
        return self.backend.post(f"/api/rounds/{self.round['round_id']}/stop")

    def version(self):
        return self.backend.get("/api/configuration").json()["version"]

    def statuses(self):
        listed = self.backend.get("/api/versions").json()
        return {version["version"]: version["status"] for version in listed}

    def set(self, **values):
        now = self.backend.get("/api/settings").json()["values"]
        assert self.backend.put("/api/settings", json=now | values).status_code == 200


@pytest.fixture
def world(backend, monkeypatch):
    """A platform whose sets hold their five tiny claims, to keep the rounds short."""
    with engine().begin() as db:
        db.execute(handler_decisions.delete().where(~handler_decisions.c.tiny))
    monkeypatch.setattr(improver, "RETRY_DELAY", 0)
    made = World(backend, Answers(actions={}, backend=backend, known={}))
    # A test's times are only noise. The rule on time is tested with the scoring.
    made.set(seconds_noise=1, seconds_tolerance=10)
    with made.client as reached:
        monkeypatch.setattr(agent_service, "client", reached)
        yield made


def test_a_round_that_keeps_its_version(world, backend):
    assert world.start(READ, change(), evaluate(), recipe(), DONE).status_code == 202
    waiting = world.round
    assert waiting["stage"] == "change_waiting"
    assert [run["claim_set"] for run in waiting["evaluations"]] == [
        "evaluation",
        "held_out",
        "held_out",
    ]
    shown = waiting["waiting"]
    assert shown["change"]["compared_with"] == 1
    assert shown["change"]["after"] == {"model": LUNA, "effort": "low"}
    assert [li["text"] for li in shown["change"]["lines"] if li["kind"] == "added"] == [
        BETTER
    ]
    assert (world.version(), world.statuses()) == (1, {1: "kept"})

    assert world.approve().status_code == 202
    judged = world.round
    assert judged["stage"] == "recipe_waiting"
    assert (judged["version"], judged["kept"]) == (2, True)
    assert judged["why"] == "It improved by more than the noise on accuracy"
    assert judged["scores_before"]["accuracy"] == 0.6
    assert judged["scores_after"]["accuracy"] == 1
    assert world.version() == 2
    saved = backend.get("/api/versions").json()[0]
    assert (saved["instructions"], saved["reason"]) == (BETTER, "Fewer mistakes.")
    assert (saved["proposed_by"], saved["approved_by"]) == (
        "The improver",
        "Dana Whitfield",
    )
    assert len(backend.get("/api/recipes").json()) == 1

    world.approve()
    done = world.round
    assert (done["stage"], done["why_stopped"]) == ("finished", None)
    assert done["finished_at"]
    assert (done["recipe_version"], done["started_by"]) == (1, "Dana Whitfield")
    assert (done["reason"], done["settings"]["accuracy_floor"]) == (
        "Fewer mistakes.",
        0.6,
    )
    assert [(p["kind"], p["status"], p["decided_by"]) for p in done["proposals"]] == [
        ("change", "approved", "Dana Whitfield"),
        ("recipe", "approved", "Dana Whitfield"),
    ]
    newest = backend.get("/api/recipes").json()[0]
    assert (newest["version"], newest["recipe"]) == (2, "1. Read.\n2. Think.")
    # Six evaluations of five claims, one call a claim, and five improver calls.
    assert done["cost"]["improver"] == pytest.approx(0.005)
    assert done["cost"]["evaluations"] == pytest.approx(0.03)
    assert done["cost"]["judge"] == pytest.approx(30 * 0.00002)
    assert done["cost"]["total"] == pytest.approx(0.0356)
    assert all(
        (bound["parallel_tool_calls"], bound["timeout"]) == (False, 300)
        for bound in world.bound
    )


def test_a_round_that_rolls_back_and_a_next_one_that_needs_no_first_evaluations(world):
    world.start(change(WORSE), evaluate(), recipe(), DONE)
    world.approve()
    judged = world.round
    assert judged["kept"] is False
    assert judged["why"] == "It missed our objective for accuracy"
    assert (world.version(), world.statuses()) == (1, {2: "rolled_back", 1: "kept"})
    world.reject("Keep the recipe short.")
    done = world.round
    assert done["stage"] == "finished"
    assert done["proposals"][1]["answer"] == "Keep the recipe short."

    world.start(READ, DONE)
    second = world.round
    assert (second["round_id"], second["evaluations"]) == (2, [])
    assert (second["stage"], second["version"]) == ("finished", None)
    [told] = [m for m in world.seen[-1] if isinstance(m, ToolMessage)]
    results = json.loads(told.text)
    [earlier] = results["earlier_rounds"]
    assert (earlier["version"], earlier["kept"]) == (2, False)
    assert earlier["held_out_after"]["accuracy"] == 0.2
    assert earlier["rejections"] == ["Keep the recipe short."]


def test_a_new_version_is_built_from_the_current_one(world):
    world.start(change(WORSE), evaluate(), DONE)
    world.approve()
    world.start(change(), evaluate(), DONE)
    assert world.round["waiting"]["change"]["compared_with"] == 1
    world.approve()
    assert world.statuses() == {3: "kept", 2: "rolled_back", 1: "kept"}
    [_, *scored] = world.backend.get("/api/scores").json()
    assert [(s["version"], s["held_out_runs"]) for s in scored] == [(2, 2), (3, 2)]


def test_the_improver_never_sees_the_held_out_claims(world, backend):
    world.start(READ, DONE)
    [told] = [m for m in world.seen[-1] if isinstance(m, ToolMessage)]
    results = json.loads(told.text)
    assert len(results["evaluation_set"]["wrong"]) == 2
    weakest = results["evaluation_set"]["explained_least_well"]
    assert len(weakest) == 3
    assert set(weakest[0]["judge"]) >= {"letter", "same_grounds", "same_section"}
    assert weakest[0]["handler"]["reason"]
    assert results["scores"]["held_out"]["accuracy"] == 0.6
    assert results["spending_left"] < 0.5
    ran = world.round["evaluations"]
    held_out = [run["run_id"] for run in ran if run["claim_set"] == "held_out"]
    for run_id in held_out:
        for claim in backend.get(f"/api/evaluations/{run_id}").json()["claims"]:
            for name in ("claim_id", "copied_from", "summary", "handler_reason"):
                assert claim[name] not in told.text


def test_a_rejections_reason_reaches_the_improver_which_proposes_again(world):
    world.start(change(WORSE), change(call_id="again"), evaluate(), DONE)
    world.reject("Too vague. Say which documents.")
    [refused] = [m for m in world.seen[-1] if isinstance(m, ToolMessage)]
    assert "Too vague. Say which documents." in refused.text
    waiting = world.round
    assert waiting["stage"] == "change_waiting"
    assert [p["status"] for p in waiting["proposals"]] == ["rejected", "waiting"]
    assert world.statuses() == {1: "kept"}
    world.approve()
    assert world.statuses() == {2: "kept", 1: "kept"}


@pytest.mark.parametrize(
    ("wrong", "why"),
    [
        (change(model="another/model"), "another/model at low isn't allowed"),
        (change(effort="high"), f"{LUNA} at high isn't allowed"),
        (change("Approve CLM-1004. RIGHT=5"), "The instructions name a claim"),
        (without(change(), "reason"), "reason"),
        (without(change(), "instructions"), "instructions"),
        (without(recipe(), "reason"), "reason"),
        (without(recipe(), "recipe"), "recipe"),
        (recipe(text=" "), "The proposal has no recipe"),
    ],
)
def test_a_proposal_no_handler_should_see_goes_back(world, wrong, why):
    world.start(wrong, DONE)
    done = world.round
    assert (done["stage"], done["proposals"]) == ("finished", [])
    [refused] = [m for m in world.seen[-1] if isinstance(m, ToolMessage)]
    assert why in refused.text
    assert world.statuses() == {1: "kept"}


def test_a_rejected_change_never_runs_if_the_models_change(world, monkeypatch):
    world.start(change(), DONE)
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    world.reject("Not now.")
    assert world.round["proposals"][0]["status"] == "rejected"
    assert (world.round["stage"], world.statuses()) == ("finished", {1: "kept"})


def test_a_second_change_and_an_early_recipe_are_refused(world):
    world.start(change(), recipe(), evaluate(), change(WORSE, call_id="two"), DONE)
    world.approve()
    refusals = [m.text for m in world.seen[-1] if getattr(m, "status", "") == "error"]
    assert len(refusals) == 2
    assert "evaluation first" in refusals[0]
    assert "already approved" in refusals[1]
    assert world.statuses() == {2: "kept", 1: "kept"}


def test_an_evaluation_with_nothing_to_test_is_refused(world):
    world.start(evaluate(), DONE)
    [refused] = [m for m in world.seen[-1] if isinstance(m, ToolMessage)]
    assert refused.text == (
        "There's no new version to evaluate. Propose a change first"
    )


def test_nothing_is_recorded_while_something_else_runs(world, monkeypatch):
    world.start(change(), evaluate(), DONE)
    started, release = threading.Event(), threading.Event()

    def work_run(run, claims):
        started.set()
        assert release.wait(10)
        api.finish_run(run)

    with monkeypatch.context() as held:
        held.setattr(dispatcher, "work_run", work_run)
        world.client.ask({"operation": "start_dispatch", "agents": 1})
        assert started.wait(10)
    before = world.rounds()
    refused = world.approve()
    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        "A dispatch is running. Try again once it ends",
    )
    assert (world.rounds(), world.statuses()) == (before, {1: "kept"})
    assert world.reject("No.").status_code == 409
    release.set()
    world.client.wait()
    second = world.backend.post("/api/agent/rounds")
    assert second.json()["detail"] == "Round 1 is still open"
    # A dispatch may run while the round waits.
    asked = {"agents": 1, "claim_set": "evaluation", "tiny": True}
    assert world.backend.post("/api/agent/evaluations", json=asked).status_code == 202
    assert world.backend.get("/api/evaluations").json()[0]["status"] == "finished"
    assert world.approve().status_code == 202


def test_a_waiting_round_survives_a_restart_and_a_working_one_is_stopped(world):
    world.start(change(), evaluate(), DONE)
    another = AgentClient(world.agent())
    another.ask({"operation": "health"})
    assert world.round["stage"] == "change_waiting"
    agent_service.client = another  # Put back by the world's monkeypatch.
    world.approve()
    assert (world.round["stage"], world.version()) == ("finished", 2)

    world.backend.post("/api/rounds", json={"handler_id": "HND-01"})
    assert world.round["stage"] == "improving"
    AgentClient(world.agent()).ask({"operation": "health"})
    assert world.round["stage"] == "stopped"
    assert world.round["why_stopped"] == "The agent was restarted"


def test_a_round_stopped_before_its_verdict_changes_nothing(world):
    world.start(change(), DONE)
    assert world.stop().status_code == 200
    stopped = world.round
    assert (stopped["stage"], stopped["why_stopped"]) == (
        "stopped",
        "Stopped by Dana Whitfield",
    )
    assert stopped["proposals"][0]["status"] == "withdrawn"
    assert (world.version(), world.statuses()) == (1, {1: "kept"})
    assert world.answer("approval", {"proposal_id": 1}).status_code == 409
    assert world.stop().status_code == 409


def test_a_round_stopped_after_its_verdict_keeps_its_version(world):
    world.start(change(), evaluate(), recipe(), DONE)
    world.approve()
    world.stop()
    assert (world.round["stage"], world.version()) == ("stopped", 2)


def test_a_round_stopped_during_its_evaluations(world, monkeypatch):
    """The claims in hand finish, no more start and the version is let go."""
    world.set(evaluation_agents=1)
    world.start(change(), evaluate(), DONE)
    answer = world.claims_model.answer
    stops = []

    def stop_first(self, claim_id):
        if not stops:
            stops.append(world.stop().status_code)
        return answer(claim_id)

    monkeypatch.setattr(Answers, "answer", stop_first)
    calls_before = world.round["cost"]["improver"]
    world.approve()
    stopped = world.round
    assert (stops, stopped["stage"], world.version()) == ([200], "stopped", 1)
    assert world.statuses() == {2: "abandoned", 1: "kept"}
    last = stopped["evaluations"][-1]
    assert (last["version"], last["status"]) == (2, "stopped")
    shown = world.backend.get(f"/api/evaluations/{last['run_id']}").json()
    assert shown["why_stopped"] == "Round 1 is over"
    assert shown["scores"]["grade"] is None
    assert shown["cost"] > 0
    # The call that asked for the evaluation, and none after the stop.
    assert stopped["cost"]["improver"] == pytest.approx(calls_before + 0.001)
    assert not world.client.is_working()


def test_a_round_keeps_the_settings_it_started_with(world):
    world.start(change(), evaluate(), DONE)
    world.set(accuracy_noise=0.9)
    world.approve()
    assert world.round["settings"]["accuracy_noise"] == 0.1
    assert world.round["kept"] is True


def test_the_improvers_model_calls_are_capped_across_its_stretches(world):
    """Eleven stretches of three calls each would come to 33."""
    replies = []
    for number in range(11):
        replies += [
            calls("read_results", {}, f"a{number}"),
            calls("read_results", {}, f"b{number}"),
            change(WORSE, call_id=f"c{number}"),
        ]
    world.start(*replies)
    rejections = 0
    while world.round["stage"] == "change_waiting":
        world.reject("Again.")
        rejections += 1
    assert (rejections, world.round["stage"]) == (10, "finished")
    assert world.round["cost"]["improver"] == pytest.approx(0.030)


def test_an_evaluation_the_round_cant_afford_is_refused(world):
    """A claim costs $0.001, so three evaluations need $0.015 and $0.011 is left."""
    world.set(round_limit=0.028)
    world.start(change(), evaluate(), DONE)
    world.approve()
    done = world.round
    assert (done["kept"], done["stage"]) == (False, "finished")
    assert done["why"].startswith("Its evaluations would cost about $0.0150")
    assert {run["version"] for run in done["evaluations"]} == {1}
    assert (done["scores_before"]["accuracy"], done["scores_after"]) == (0.6, None)
    assert world.statuses() == {2: "rolled_back", 1: "kept"}


def test_an_evaluation_the_limit_cuts_short_shows_as_stopped(world):
    """The new version costs far more than the estimate, one claim at a time."""
    world.set(round_limit=0.05, evaluation_agents=1)
    world.start(change(), evaluate(), recipe(), DONE)
    world.claims_model.cost = 0.01
    world.approve()
    done = world.round
    last = done["evaluations"][-1]
    assert (last["version"], last["status"]) == (2, "stopped")
    assert (done["kept"], done["stage"]) == (False, "finished")
    assert "ran out during the evaluations" in done["why"]
    shown = world.backend.get(f"/api/evaluations/{last['run_id']}").json()
    assert shown["why_stopped"] == "Round 1 has spent its limit of $0.05"
    unstarted = [c for c in shown["claims"] if c["status"] == "waiting"]
    assert unstarted
    assert done["cost"]["total"] < 0.05 + 0.01 + 0.001
    assert world.statuses() == {2: "rolled_back", 1: "kept"}


def test_the_limit_can_run_out_in_the_first_evaluations(world):
    world.set(round_limit=0.0025, evaluation_agents=1)
    world.start(READ)
    stopped = world.round
    assert stopped["stage"] == "stopped"
    assert "ran out during the evaluations" in stopped["why_stopped"]
    assert world.seen == []


def test_a_round_that_spends_its_limit_makes_no_more_model_calls(world):
    world.set(round_limit=0.016)
    world.start(READ, READ, READ)
    assert world.round["stage"] == "finished"
    assert len(world.seen) == 1


def test_the_evaluations_save_nothing_in_the_improvers_thread(world):
    world.start(change(), evaluate(), recipe(), DONE)
    world.approve()
    [thread] = [t for t in world.saver.storage]
    assert set(world.saver.storage[thread]) == {""}
    held = str(list(world.saver.list({"configurable": {"thread_id": thread}})))
    assert "work_claim" not in held


def test_the_traces_of_a_round(world):
    world.start(change(), evaluate(), DONE)
    world.approve()
    assert "Improvement round 1" in world.trace.sessions
    tags = [tags for tags in world.trace.sessions.values() if tags]
    assert ["evaluation-1", "round-1"] in tags
    assert ["evaluation-6", "round-1"] in tags


def test_only_a_senior_handler_runs_a_round(world):
    world.start(change(), DONE)
    before = world.rounds()
    stubs.sign_in(world.backend, stubs.MARCUS)
    tried = [world.start(), world.approve(), world.reject("No."), world.stop()]
    assert [refused.status_code for refused in tried] == [403] * 4
    assert world.rounds() == before
    named = {"proposal_id": 1, "handler_id": "HND-02", "approved": True, "reason": None}
    sent = world.backend.post("/api/rounds/1/decision", json=named)
    assert (sent.status_code, world.statuses()) == (403, {1: "kept"})


def refusal(status, source):
    metadata = {"limit_source": source} if source else {}
    body = {"message": "Key limit exceeded", "metadata": metadata}
    request = httpx.Request("POST", "https://openrouter.test")
    response: Any = httpx.Response(status, request=request)
    return harness.APIStatusError("Refused", response=response, body=body)


@pytest.mark.parametrize("status", [402, 403])
def test_openrouters_own_limit_stops_a_round_with_the_reason(world, status):
    world.start(change(), evaluate(), DONE)
    spent = refusal(status, "openrouter_key_limit")

    def refuse(self, *args, **kwargs):
        raise spent

    world.claims_model.__class__ = type("Broke", (Answers,), {"_generate": refuse})
    world.approve()
    stopped = world.round
    assert stopped["stage"] == "stopped"
    assert "our spending limit there is used up (key limit)" in stopped["why_stopped"]
    assert world.statuses() == {2: "abandoned", 1: "kept"}
    last = world.backend.get("/api/evaluations").json()[0]
    assert (last["status"], "used up" in last["why_stopped"]) == ("stopped", True)
    assert not world.client.is_working()


def test_openrouters_limit_stops_a_dispatch_and_fails_no_claim(world):
    spent = refusal(403, "openrouter_key_limit")

    def refuse(self, *args, **kwargs):
        raise spent

    world.claims_model.__class__ = type("Broke", (Answers,), {"_generate": refuse})
    world.backend.post("/api/agent/dispatches", json={"agents": 3})
    run = world.backend.get("/api/dispatches/current").json()
    assert (run["status"], "used up" in run["why_stopped"]) == ("stopped", True)
    queue = world.backend.get("/api/claims").json()
    assert {claim["failures"] for claim in queue} == {0}
    started = [claim for claim in queue if claim["status"] == "in_progress"]
    assert 1 <= len(started) <= 6


def test_which_refusals_are_waited_out():
    with pytest.raises(harness.ModelRateLimitError), harness.spending_refusals():
        raise refusal(402, "openrouter_in_flight_budget")
    with pytest.raises(harness.OutOfCredit), harness.spending_refusals():
        raise refusal(402, None)
    with pytest.raises(harness.APIStatusError), harness.spending_refusals():
        raise refusal(403, None)
    assert harness.may_pass(harness.ModelRateLimitError("Slow down"))
    assert not harness.may_pass(harness.OutOfCredit("Spent"))


def test_a_broken_improver_stops_its_round(world):
    world.start()  # With no reply left, the stub raises.
    assert world.round["stage"] == "stopped"
    assert world.round["why_stopped"].startswith("The work broke off")


def test_a_reply_that_was_cut_off_is_asked_for_again(world):
    world.start(cut_off(AIMessage(content="Be fair, be")), change())
    assert world.round["stage"] == "change_waiting"
    # Both replies are paid for.
    assert world.round["cost"]["improver"] == pytest.approx(0.002)


def test_replies_that_are_always_cut_off_stop_the_round_with_the_reason(world):
    world.start(*(cut_off(AIMessage(content="Be fair, be")) for _ in range(4)))
    assert world.round["stage"] == "stopped"
    assert "MAX_REPLY_TOKENS" in world.round["why_stopped"]


def test_a_round_when_the_judge_is_down_rolls_back(world, monkeypatch):
    away = stubs.judge(lambda _: httpx.Response(503, json={"error": {}}))
    monkeypatch.setattr(judge, "client", away)
    world.start(change(), evaluate(), DONE)
    world.approve()
    assert world.round["kept"] is False
    assert world.round["why"] == "None of its explanations could be graded"


def test_the_improvers_instructions_wrap_the_recipe(world):
    world.start(DONE)
    [system, *_] = world.seen[0]
    around, given = system.text.split("# Your recipe")
    assert "## Your goal" in around
    assert not re.search(r"^\s*\d+\. ", around, re.MULTILINE)
    [first] = world.backend.get("/api/recipes").json()
    assert given.strip() == first["recipe"].strip()
