import asyncio
import json

import httpx
import pytest
from langchain_core.exceptions import ModelAPIError
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.checkpoint.memory import InMemorySaver

from agent import api, harness, tools
from agent.tests.stubs import (
    REASON,
    Trace,
    calls,
    claim_agent,
    cut_off,
    decision,
    script,
    work_claim,
)
from backend import models
from context import server

PROVIDER_ERROR = ModelAPIError("The model provider is busy")


def work(claim_id, model, callbacks=()):
    return work_claim(claim_id, claim_agent(model, callbacks=callbacks))


def steps(backend, claim_id):
    """The claim agent's steps, which follow the security check's."""
    [check, *taken] = backend.get(f"/api/claims/{claim_id}/steps").json()
    assert check["kind"] == "check"
    return [step for step in taken if step["kind"] != "check"]


def claim(backend, claim_id):
    return backend.get(f"/api/claims/{claim_id}").json()


def sign_off(backend, claim_id):
    assert backend.post(f"/api/claims/{claim_id}/sign-off").is_success


def approve(payout=420, **kwargs):
    decide = calls("record_decision", decision("approve", payout), "1")
    return script(decide, **kwargs)


def test_approves_and_pays(backend):
    model = script(
        AIMessage(
            content="I will read the claim first.",
            tool_calls=[{"name": "get_claim", "args": {}, "id": "1"}],
        ),
        calls("get_policy", {}, "2"),
        calls("get_claim_history", {}, "3"),
        calls("record_decision", decision("approve", 420), "4"),
    )
    line = work("CLM-1001", model)
    assert line == "CLM-1001: approve $420.00, paid"
    record = claim(backend, "CLM-1001")
    assert record["status"] == "decided"
    assert record["decision"]["reason"] == REASON
    assert record["payment"]["amount"] == 420
    recorded = steps(backend, "CLM-1001")
    assert [(s["kind"], s["name"]) for s in recorded] == [
        ("reply", ""),
        ("tool_call", "get_claim"),
        ("tool_result", "get_claim"),
        ("tool_call", "get_policy"),
        ("tool_result", "get_policy"),
        ("tool_call", "get_claim_history"),
        ("tool_result", "get_claim_history"),
        ("tool_call", "record_decision"),
        ("tool_result", "record_decision"),
        ("tool_call", "pay_claim"),
        ("tool_result", "pay_claim"),
    ]
    assert len({s["thread_id"] for s in recorded}) == 1
    assert json.loads(recorded[1]["content"]) == {}
    assert "Rome" in recorded[2]["content"]
    assert json.loads(recorded[-1]["content"])["amount"] == 420


def test_the_system_prompt_is_the_instructions_alone(backend):
    model = approve()
    work("CLM-1001", model)
    system = model.seen[0][0]
    assert isinstance(system, SystemMessage)
    assert system.text == backend.get("/api/configuration").json()["instructions"]
    assert "## 10. How we work out your payment" not in system.text
    assert model.seen[0][1].text == "Please decide CLM-1001."


def test_an_approval_over_the_limit_waits_for_a_handler(backend):
    line = work("CLM-1003", approve(3750))
    assert line == "CLM-1003: approve $3,750.00, waiting for sign-off"
    record = claim(backend, "CLM-1003")
    assert record["status"] == "waiting_for_sign_off"
    assert record["payment"] is None
    assert steps(backend, "CLM-1003")[-1]["name"] == "record_decision"


def test_a_sign_off_pays_and_leaves_the_agent_nothing_to_do(backend):
    saver = InMemorySaver()
    work_claim("CLM-1003", claim_agent(approve(3750), saver))
    held = "Claim CLM-1003 is waiting for sign-off, so there is nothing to do"
    assert work_claim("CLM-1003", claim_agent(script(), saver)) == held
    sign_off(backend, "CLM-1003")
    record, taken = claim(backend, "CLM-1003"), steps(backend, "CLM-1003")
    assert (record["status"], record["payment"]["amount"]) == ("decided", 3750)
    idle = script()
    line = work_claim("CLM-1003", claim_agent(idle, saver))
    assert line == "Claim CLM-1003 is decided, so there is nothing to do"
    assert (idle.seen, idle.checked) == ([], [])
    assert steps(backend, "CLM-1003") == taken
    assert "pay_claim" not in [step["name"] for step in taken]


def test_a_limit_that_falls_before_the_payment_leaves_it_to_a_handler(
    backend, monkeypatch
):
    real_pay = api.pay_claim

    def pay_claim(claim_id, amount):
        values = backend.get("/api/settings").json()["values"]
        backend.put("/api/settings", json=values | {"approval_limit": 100})
        return real_pay(claim_id, amount)

    monkeypatch.setattr(api, "pay_claim", pay_claim)
    line = work("CLM-1001", approve())
    assert line == "CLM-1001: approve $420.00, waiting for sign-off"
    refusal = json.loads(steps(backend, "CLM-1001")[-1]["content"])["detail"]
    assert refusal == "A payment over $100.00 needs a handler's sign-off"
    sign_off(backend, "CLM-1001")
    assert claim(backend, "CLM-1001")["payment"]["amount"] == 420


def test_a_refused_decision_goes_back_to_the_model(backend):
    model = script(
        calls("record_decision", decision("approve", 0), "1"),
        calls("record_decision", decision("approve", 420), "2"),
    )
    assert work("CLM-1001", model) == "CLM-1001: approve $420.00, paid"
    refusal = model.seen[1][-1].text
    assert "Claims manual section 14: an approval needs a payout" in refusal
    assert steps(backend, "CLM-1001")[1]["content"] == refusal


def test_an_approval_with_no_calculation_is_put_right(backend):
    line = {"description": "Taxi", "amount": 80, "kind": "expense"}
    delay = {"benefit": "trip_delay", "lines": [line]}
    model = script(
        calls("record_decision", decision("approve", 80), "1"),
        calls("calculate_payout", delay, "2"),
        calls("record_decision", decision("approve", 80), "3"),
        calculates=False,
    )
    assert work("CLM-1001", model) == "CLM-1001: approve $80.00, paid"
    assert json.loads(model.seen[1][-1].text) == {
        "detail": "Claims manual section 14: an approval needs a calculation of its"
        " payout",
        "refused_by": "app",
    }
    record = claim(backend, "CLM-1001")["decision"]
    assert record["decided_by"] == "UnderCover Agent, version 1"
    assert record["calculation"] == {
        "lines": [{"step": "Taxi", "amount": 80}],
        "payout": 80,
    }


def test_bad_arguments_go_back_to_the_model(backend):
    model = script(
        calls("read_section", {"document": "the manual", "number": 7}, "1"),
        calls("record_decision", decision("decline", 0), "2"),
    )
    assert work("CLM-1001", model) == "CLM-1001: decline"
    assert "claims_manual" in json.loads(model.seen[1][-1].text)["detail"]


def test_declines(backend):
    model = script(
        calls("record_decision", decision("decline", 0), "1"),
    )
    assert work("CLM-1004", model) == "CLM-1004: decline"
    assert claim(backend, "CLM-1004")["payment"] is None


def test_a_decided_claim_has_nothing_to_do(backend):
    refer = calls("record_decision", decision("refer", 0), "1")
    assert work("CLM-1004", script(refer)) == "CLM-1004: refer"
    assert claim(backend, "CLM-1004")["payment"] is None
    before = steps(backend, "CLM-1004")
    line = work("CLM-1004", script(AIMessage(content="Again.")))
    assert line == "Claim CLM-1004 is decided, so there is nothing to do"
    assert steps(backend, "CLM-1004") == before


def test_a_provider_error_is_tried_again(backend):
    model = approve(errors=[PROVIDER_ERROR])
    line = work("CLM-1001", model)
    assert line == "CLM-1001: approve $420.00, paid"
    assert claim(backend, "CLM-1001")["failures"] == 0


def test_an_error_in_place_of_a_reply_is_tried_again(backend):
    """OpenRouter can answer 200 with an error, which ChatOpenAI raises like this."""
    model = approve(errors=[ValueError({"code": 502, "message": "Bad gateway"})])
    assert work("CLM-1001", model) == "CLM-1001: approve $420.00, paid"


def test_a_claim_that_keeps_failing_is_left_for_a_handler(backend):
    errors = [PROVIDER_ERROR] * (harness.MODEL_RETRIES + 1)
    first = work("CLM-1001", script(errors=errors))
    assert first == (
        "CLM-1001: failed (ModelAPIError: The model provider is busy),"
        " back in the queue for another try"
    )
    record = claim(backend, "CLM-1001")
    assert record["status"] == "waiting"
    assert record["failures"] == 1
    second = work("CLM-1001", script(errors=errors))
    assert second == (
        "CLM-1001: failed again (ModelAPIError: The model provider is busy),"
        " left for a handler"
    )
    assert claim(backend, "CLM-1001")["status"] == "left_for_handler"
    failures = [s for s in steps(backend, "CLM-1001") if s["kind"] == "error"]
    assert [s["content"] for s in failures] == [
        "ModelAPIError: The model provider is busy"
    ] * 2
    assert failures[0]["thread_id"] != failures[1]["thread_id"]


def test_finishing_without_a_decision_is_a_failure(backend):
    line = work("CLM-1001", script(AIMessage(content="Not sure.")))
    assert line == (
        "CLM-1001: failed (the agent finished without recording a decision),"
        " back in the queue for another try"
    )
    assert claim(backend, "CLM-1001")["status"] == "waiting"


def test_a_reply_that_was_cut_off_decides_nothing(backend):
    decide = calls("record_decision", decision("approve", 420), "1")
    line = work("CLM-1001", script(cut_off(decide)))
    assert "cut off after 20 tokens" in line
    assert "back in the queue for another try" in line
    assert claim(backend, "CLM-1001")["decision"] is None


def test_a_failed_claim_starts_afresh(backend):
    saver = InMemorySaver()
    wandering = script(calls("get_claim", {}, "1"), AIMessage(content="Hm."))
    work_claim("CLM-1001", claim_agent(wandering, saver))
    first = claim(backend, "CLM-1001")
    assert (first["status"], first["failures"]) == ("waiting", 1)
    model = approve()
    work_claim("CLM-1001", claim_agent(model, saver))
    assert [type(message) for message in model.seen[0]] == [SystemMessage, HumanMessage]
    assert claim(backend, "CLM-1001")["thread_id"] != first["thread_id"]


def test_too_many_model_calls_is_a_failure(backend):
    looks = [calls("get_claim", {}, str(n)) for n in range(31)]
    model = script(*looks)
    line = work("CLM-1001", model)
    assert "the agent reached its limit of 30 model calls" in line.lower()
    assert len(model.seen) == 30
    assert claim(backend, "CLM-1001")["failures"] == 1


def test_a_backend_call_that_times_out_is_tried_again(backend, monkeypatch):
    real_call = api.call
    timeouts = [httpx.ReadTimeout("timed out")]
    model = script(
        calls("get_claim", {}, "0"),
        *approve().messages,
    )

    def call(method, path, body=None):
        asked = model.seen and (method, path) == ("GET", "/claims/CLM-1001")
        if asked and timeouts:
            raise timeouts.pop()
        return real_call(method, path, body)

    monkeypatch.setattr(api, "call", call)
    line = work("CLM-1001", model)
    assert line == "CLM-1001: approve $420.00, paid"
    assert len(model.seen) == 2
    results = [s for s in steps(backend, "CLM-1001") if s["name"] == "get_claim"]
    assert "Rome" in results[1]["content"]


def test_an_error_while_paying_leaves_the_payment_to_the_next_run(backend, monkeypatch):
    real_call, saver = api.call, InMemorySaver()

    def call(method, path, body=None):
        if path.endswith("/payment"):
            raise httpx.ConnectError("The backend went away")
        return real_call(method, path, body)

    monkeypatch.setattr(api, "call", call)
    line = work_claim("CLM-1001", claim_agent(approve(), saver))
    assert line == (
        "CLM-1001: approve $420.00, not paid yet,"
        " after an error: ConnectError: The backend went away"
    )
    record = claim(backend, "CLM-1001")
    assert (record["status"], record["failures"]) == ("in_progress", 0)
    assert record["payment"] is None
    monkeypatch.setattr(api, "call", real_call)
    line = work_claim("CLM-1001", claim_agent(script(), saver))
    assert line == "CLM-1001: approve $420.00, paid"


def test_records_the_sections_it_reads(backend, context_layer):
    model = script(
        calls("search_documents", {"query": "wild animal"}, "1"),
        calls("read_section", {"document": "claims_manual", "number": 7}, "2"),
        AIMessage(content="Read the notes."),
    )
    work("CLM-1020", model)
    recorded = steps(backend, "CLM-1020")
    assert [(s["kind"], s["name"]) for s in recorded[:5]] == [
        ("tool_call", "search_documents"),
        ("lookup", "search_documents"),
        ("tool_call", "read_section"),
        ("lookup", "read_section"),
        ("reply", ""),
    ]
    looked_up = json.loads(recorded[1]["content"])
    assert looked_up["asked"] == {"query": "wild animal"}
    [found] = looked_up["found"]["sections"]
    assert (found["document"], found["number"]) == ("claims_manual", 7)
    assert json.loads(recorded[2]["content"]) == {
        "document": "claims_manual",
        "number": 7,
    }
    section = json.loads(recorded[3]["content"])["found"]
    assert section["sources"] == [
        {
            "file": "claims_manual.md",
            "system": "Claims operations",
            "owner": "Head of claims operations",
            "reviewed": "2026-09-01",
        }
    ]
    assert section["title"] == "Interpretation notes"
    assert "Monkeys, gulls, bears" in section["text"]


def test_works_out_the_payout_with_the_tool(backend):
    claimed = {
        "benefit": "trip_delay",
        "lines": [{"description": "Taxi", "amount": 80, "kind": "expense"}],
    }
    model = script(
        calls("calculate_payout", claimed, "1"),
        calls("record_decision", decision("approve", 80), "2"),
    )
    work("CLM-1001", model)
    result = steps(backend, "CLM-1001")[1]
    assert (result["kind"], result["name"]) == ("tool_result", "calculate_payout")
    assert json.loads(result["content"])["payout"] == 80
    assert model.seen[1][-1].text == result["content"]


def test_the_tools_and_what_the_model_gives_them():
    given = {tool.name: set(tool.args) for tool in tools.CLAIM_TOOLS}
    assert given == {
        "get_claim": set(),
        "get_policy": set(),
        "get_claim_history": set(),
        "lookup_term": {"term"},
        "describe_fields": {"record"},
        "get_plan": {"plan"},
        "get_claim_rules": set(),
        "search_reference_data": {"query"},
        "search_documents": {"query"},
        "read_section": {"document", "number"},
        "calculate_payout": {"benefit", "lines", "paid_by_others"},
        "record_decision": {"decision", "payout", "reason", "section"},
    }


def test_the_lookups_are_the_context_layers_own_tools():
    listed = asyncio.run(server.build_server(None).list_tools())
    theirs = {t.name: (t.description, inputs(t.inputSchema)) for t in listed}
    ours = {
        t.name: (
            t.description,
            inputs(convert_to_openai_tool(t)["function"]["parameters"]),
        )
        for t in tools.CONTEXT_TOOLS
    }
    assert ours == theirs


def inputs(schema):
    """What the model may give for each input of a tool."""
    return {
        name: (given["type"], given.get("enum"))
        for name, given in schema["properties"].items()
        if name != "runtime"
    }


def test_the_model_cannot_decide_another_claim(backend):
    other = decision("decline", 0) | {"claim_id": "CLM-1002"}
    work("CLM-1001", script(calls("record_decision", other, "1")))
    assert claim(backend, "CLM-1001")["decision"]["decision"] == "decline"
    assert claim(backend, "CLM-1002")["status"] == "waiting"


def test_a_search_that_finds_nothing_says_so(backend, context_layer):
    model = script(
        calls("search_documents", {"query": "zeppelin"}, "1"),
        calls("search_documents", {"query": ""}, "2"),
        calls("record_decision", decision("decline", 0), "3"),
    )
    assert work("CLM-1001", model) == "CLM-1001: decline"
    assert json.loads(model.seen[1][-1].text)["sections"] == []
    assert json.loads(model.seen[2][-1].text) == {
        "detail": "A search needs a word or phrase to look for",
        "refused_by": "context",
    }


def test_the_payout_tool_offers_what_the_backend_takes():
    assert api.Benefit == models.Benefit
    assert api.LineKind == models.LineKind
    assert set(tools.Line.model_fields) == set(models.Line.model_fields)


def test_a_claims_work_is_traced_in_one_session(backend):
    trace = Trace()
    work("CLM-1001", approve(), [trace])
    thread_id = steps(backend, "CLM-1001")[0]["thread_id"]
    assert trace.sessions == {f"CLM-1001-{thread_id}": None}


def test_tracing_is_off_without_langfuse_keys(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    assert harness.tracing() == []


def test_tracing_is_off_without_langfuses_package(monkeypatch):
    """The packages on Runtime leave it out, whatever the keys say."""
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setattr(harness, "find_spec", lambda name: None)
    assert harness.tracing() == []


def test_the_key_is_read_for_each_request(backend, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_API_KEY", "set-after-the-agent-was-imported")
    assert api.get_claim("CLM-1001")["claim_id"] == "CLM-1001"


def test_a_wrong_key_stops_the_work(monkeypatch):
    refuses = httpx.MockTransport(lambda request: httpx.Response(401))
    client = httpx.Client(transport=refuses)
    monkeypatch.setattr(api, "client", client)
    monkeypatch.setenv("UNDERCOVER_API_KEY", "wrong")
    with pytest.raises(httpx.HTTPStatusError, match="401"):
        work("CLM-1001", approve())
