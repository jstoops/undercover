"""The time and cost of the claim agent's work, as the backend records them."""

from datetime import datetime, timedelta

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import select

from agent import api
from agent.tests.stubs import calls, claim_agent, decision, script, work_claim
from backend import db as database
from backend.tables import model_calls, work

CLAIM = "CLM-1003"


def costing(reply, cost, tokens_in=1000, tokens_out=50):
    """Give a scripted reply the usage OpenRouter reports."""
    reply.response_metadata["token_usage"] = {
        "prompt_tokens": tokens_in,
        "completion_tokens": tokens_out,
        "cost": cost,
    }
    return reply


def look(cost=0.002):
    return costing(calls("get_claim", {"claim_id": CLAIM}, "look"), cost)


def approve(payout, cost=0.003):
    return costing(
        calls("record_decision", decision("approve", payout), "decide"), cost
    )


def rows(table):
    with database.engine().connect() as db:
        return [dict(row) for row in db.execute(select(table)).mappings()]


def agents_calls():
    """The claim agent's model calls; the stub's security checks cost nothing."""
    return [call for call in rows(model_calls) if call["cost"]]


def test_each_model_call_is_recorded_with_its_tokens_and_cost(backend):
    work_claim(CLAIM, claim_agent(script(look(), approve(420))))
    [stretch] = rows(work)
    assert (stretch["claim_id"], stretch["run_id"]) == (CLAIM, None)
    assert stretch["seconds"] >= 0
    used = {"work_id": stretch["work_id"], "tokens_in": 1000, "tokens_out": 50}
    assert agents_calls() == [
        {"call_id": 2, **used, "cost": 0.002},
        {"call_id": 3, **used, "cost": 0.003},
    ]


def test_the_wait_for_a_sign_off_is_left_out(backend, monkeypatch):
    wait = timedelta(0)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return super().now(tz) + wait

    monkeypatch.setattr(database, "datetime", Clock)
    saver = InMemorySaver()
    work_claim(CLAIM, claim_agent(script(approve(3750)), saver))
    wait = timedelta(days=2)
    backend.post(f"/api/claims/{CLAIM}/sign-off")
    work_claim(CLAIM, claim_agent(script(), saver))
    assert backend.get(f"/api/claims/{CLAIM}").json()["payment"]
    first, second = rows(work)
    apart = datetime.fromisoformat(second["started_at"]) - datetime.fromisoformat(
        first["finished_at"]
    )
    assert apart > timedelta(days=1)
    assert max(first["seconds"], second["seconds"]) < 60


def test_a_failed_attempt_keeps_its_cost_and_time(backend):
    lost = costing(AIMessage(content="Not sure."), 0.004)
    agent = claim_agent(script(lost, approve(420)))
    work_claim(CLAIM, agent)
    work_claim(CLAIM, agent)
    assert [stretch["seconds"] >= 0 for stretch in rows(work)] == [True, True]
    spent = [(call["work_id"], call["cost"]) for call in agents_calls()]
    assert spent == [(1, 0.004), (2, 0.003)]


def test_a_carried_on_claim_records_against_its_new_stretch(backend):
    saver, stopped = InMemorySaver(), script()

    def replies():
        yield look()
        raise KeyboardInterrupt

    stopped.messages = replies()
    with pytest.raises(KeyboardInterrupt):
        work_claim(CLAIM, claim_agent(stopped, saver))
    work_claim(CLAIM, claim_agent(script(approve(420)), saver))
    spent = [(call["work_id"], call["cost"]) for call in agents_calls()]
    assert spent == [(1, 0.002), (2, 0.003)]


def test_a_reply_and_its_steps_reach_the_backend_in_one_call(backend, monkeypatch):
    sent, real_call = [], api.call

    def call(method, path, body=None):
        sent.append(path)
        return real_call(method, path, body)

    monkeypatch.setattr(api, "call", call)
    both = [
        {"name": "get_policy", "args": {"policy_id": "POL-2001"}, "id": "1"},
        {"name": "get_claim_history", "args": {"customer_id": "CUS-3001"}, "id": "2"},
    ]
    reply = AIMessage(content="I will read the records.", tool_calls=both)
    work_claim(CLAIM, claim_agent(script(reply, approve(420))))
    assert sent.count("/work/1/model-calls") == 3
    steps = backend.get(f"/api/claims/{CLAIM}/steps").json()
    assert [(s["kind"], s["name"]) for s in steps[:4]] == [
        ("check", ""),
        ("reply", ""),
        ("tool_call", "get_policy"),
        ("tool_call", "get_claim_history"),
    ]
