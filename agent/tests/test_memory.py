"""What the agent remembers of a customer, on a stand-in for AgentCore Memory."""

import json
import logging
from datetime import UTC, datetime
from typing import Any

import pytest
from botocore.exceptions import EndpointConnectionError
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.base import BaseStore, PutOp, SearchItem, SearchOp

from agent import api, harness, memory
from agent.tests.stubs import (
    calls,
    claim_agent,
    decision,
    screening,
    script,
    work_claim,
)

CLAIM, CUSTOMER = "CLM-1001", "CUS-3001"
WHEN = datetime(2026, 12, 30, tzinfo=UTC)
AWAY = EndpointConnectionError(endpoint_url="https://memory.test")


class StandInStore(BaseStore):
    """Keeps what is saved, and finds the memories it is given, or fails."""

    def __init__(self, found=(), error=None):
        self.found, self.error = list(found), error
        self.saved, self.searched = [], []

    def batch(self, ops) -> list[Any]:
        return [self.answer(op) for op in ops]

    async def abatch(self, ops) -> list[Any]:
        return self.batch(ops)

    def answer(self, op):
        if self.error:
            raise self.error
        if isinstance(op, PutOp) and op.value:
            self.saved.append((op.namespace, op.value["message"]))
            return None
        assert isinstance(op, SearchOp)
        self.searched.append((op.namespace_prefix, op.query))
        return [
            SearchItem(
                namespace=op.namespace_prefix,
                key=str(number),
                value={"content": text, "namespaces": [path]},
                created_at=WHEN,
                updated_at=WHEN,
            )
            for number, (path, text) in enumerate(self.found)
        ]


def decide(kind="approve", payout=420):
    return calls("record_decision", decision(kind, payout), "d")


def steps(backend, kind):
    taken = backend.get(f"/api/claims/{CLAIM}/steps").json()
    return [json.loads(step["content"]) for step in taken if step["kind"] == kind]


def test_a_decided_claim_is_saved_as_two_events(backend):
    store = StandInStore()
    line = work_claim(CLAIM, claim_agent(script(decide()), store=store))
    assert line == "CLM-1001: approve $420.00, paid"
    [(first, claimed), (second, decided)] = store.saved
    assert first == second == (CUSTOMER, CLAIM)
    assert isinstance(claimed, HumanMessage)
    assert isinstance(decided, AIMessage)
    assert claimed.text == (
        "Claim CLM-1001, for trip delay: Flight home canceled by the airline, rebooked"
        " the next morning. It happened on 2026-06-18 in Rome, Italy. Items claimed:"
        " Airport hotel, one night, $245.00; Dinner and breakfast, $95.00; Taxis"
        " between the airport and the hotel, $80.00."
    )
    assert decided.text == (
        "Decision on claim CLM-1001: approve, with a payout of $420.00. The delay was"
        " over the waiting period. The receipts total $420.00. It relies on Section 3,"
        " Trip Delay."
    )
    assert steps(backend, "memory_save") == [
        {"claim": claimed.text, "decision": decided.text}
    ]


def test_an_approval_that_waits_for_a_handler_is_saved(backend):
    store = StandInStore()
    work_claim(CLAIM, claim_agent(script(decide(payout=1500)), store=store))
    assert api.get_claim(CLAIM)["status"] == "waiting_for_sign_off"
    assert len(store.saved) == 2


def test_a_claim_with_no_decision_of_the_agents_isnt_saved(backend):
    store = StandInStore()
    undecided = script(AIMessage("I can't decide."))
    work_claim(CLAIM, claim_agent(undecided, store=store))
    flagged = script(screenings=[screening(True, "It asks for an approval.")])
    line = work_claim("CLM-1002", claim_agent(flagged, store=store))
    assert line == "CLM-1002: refer"
    assert store.saved == []


def test_an_evaluations_copy_has_no_memory(backend):
    asked = {"agents": 5, "claim_set": "evaluation", "tiny": True}
    run = backend.post("/api/evaluations", json=asked).json()
    store, model = StandInStore(), script(decide("decline", 0))
    claim_agent(model, store=store).run_claim(run["claims"][0]["claim_id"], run)
    assert (store.saved, store.searched) == ([], [])
    assert "record_decision" in model.bound
    assert "search_memory" not in model.bound


def test_there_is_no_memory_until_it_is_set(backend):
    assert memory.open_store() is None
    model = script(decide("decline", 0))
    work_claim(CLAIM, claim_agent(model))
    assert "search_memory" not in model.bound
    assert steps(backend, "memory_save") == []


def test_a_search_finds_only_this_customers_earlier_claims(backend):
    found = [
        (f"/customers/{CUSTOMER}/claims/{CLAIM}/", "This very claim."),
        (f"/customers/{CUSTOMER}/facts/", "They travel with a camera."),
        (f"/customers/{CUSTOMER}/claims/CLM-0990/", "An earlier delay was paid."),
        (f"/customers/{CUSTOMER}9/facts/", "Someone else's fact."),
    ]
    store, query = StandInStore(found), {"query": "/customers/CUS-3002 delays"}
    model = script(calls("search_memory", query, "1"), decide("decline", 0))
    work_claim(CLAIM, claim_agent(model, store=store))
    assert "search_memory" in model.bound
    assert store.searched == [(("customers", CUSTOMER), query["query"])]
    answer = {"memories": ["They travel with a camera.", "An earlier delay was paid."]}
    assert json.loads(model.seen[1][-1].text) == answer
    assert steps(backend, "memory_search") == [{"asked": query, "found": answer}]


def test_a_memory_that_cant_be_reached_stops_nothing(backend, caplog):
    store = StandInStore(error=AWAY)
    model = script(calls("search_memory", {"query": "delays"}, "1"), decide())
    with caplog.at_level(logging.WARNING):
        line = work_claim(CLAIM, claim_agent(model, store=store))
    assert line == "CLM-1001: approve $420.00, paid"
    [refusal] = steps(backend, "refusal")
    assert refusal["refused_by"] == "memory"
    assert "can't be searched" in refusal["detail"]
    assert json.loads(model.seen[1][-1].text) == refusal
    [warning] = [r for r in caplog.records if r.name == "agent.memory"]
    assert "Claim CLM-1001 wasn't saved to memory" in warning.getMessage()
    assert steps(backend, "memory_save") == []


def test_a_claim_carried_on_isnt_saved_again(backend, monkeypatch):
    def stop(**arguments):
        raise KeyboardInterrupt

    store, saver = StandInStore(), InMemorySaver()
    with monkeypatch.context() as stopped:
        stopped.setattr(api, "pay_claim", stop)
        with pytest.raises(KeyboardInterrupt):
            work_claim(CLAIM, claim_agent(script(decide()), saver, store=store))
    assert len(store.saved) == 2
    line = work_claim(CLAIM, claim_agent(script(), saver, store=store))
    assert line == "CLM-1001: approve $420.00, paid"
    assert len(store.saved) == 2


@pytest.fixture
def agentcore(aws, monkeypatch):
    """The real store, with each call to AWS answered here in its place."""
    monkeypatch.setenv("UNDERCOVER_MEMORY_ID", "undercover_memory-abc1234567")
    store, sent = memory.open_store(), []
    record = {
        "memoryRecordId": "mem-1",
        "content": {"text": "An earlier delay was paid."},
        "namespaces": [f"/customers/{CUSTOMER}/facts/"],
    }

    class Answered:
        status_code = 200

    def answer(model, params, **kwargs):
        sent.append((model.name, params["url_path"], json.loads(params["body"])))
        return Answered(), {"memoryRecordSummaries": [record]}

    assert isinstance(store, memory.AgentCoreMemoryStore)
    store.client.meta.events.register("before-call.bedrock-agentcore.*", answer)
    return store, sent


def test_what_agentcore_is_sent(backend, agentcore):
    store, sent = agentcore
    model = script(calls("search_memory", {"query": "delays"}, "1"), decide())
    work_claim(CLAIM, claim_agent(model, store=store))
    assert json.loads(model.seen[1][-1].text)["memories"] == [
        "An earlier delay was paid."
    ]
    search, *events = sent
    assert search[0] == "RetrieveMemoryRecords"
    assert search[2]["namespacePath"] == f"/customers/{CUSTOMER}"
    assert search[2]["searchCriteria"]["searchQuery"] == "delays"
    said = []
    for name, path, body in events:
        assert name == "CreateEvent"
        assert "undercover_memory-abc1234567" in path
        assert (body["actorId"], body["sessionId"]) == (CUSTOMER, CLAIM)
        said += [part["conversational"]["role"] for part in body["payload"]]
    assert said == ["USER", "ASSISTANT"]


def test_a_refusal_by_aws_is_one_too(agentcore, monkeypatch):
    store, _ = agentcore
    error = memory.ClientError({"Error": {"Code": "AccessDeniedException"}}, "Retrieve")

    def refuse(**kwargs):
        raise error

    monkeypatch.setattr(store.client, "retrieve_memory_records", refuse)
    with pytest.raises(api.MemoryRefused, match="AccessDenied"):
        memory.search(store, CUSTOMER, CLAIM, "delays")


def test_the_instructions_name_every_tool():
    path = harness.__file__.replace("harness.py", "../backend/instructions/claim.md")
    with open(path, encoding="utf-8") as file:
        text = file.read()
    for tool in [*harness.tools.CLAIM_TOOLS, harness.tools.search_memory]:
        assert f"`{tool.name}`" in text, tool.name
