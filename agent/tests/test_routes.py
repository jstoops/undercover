"""The claim agent on both routes: straight to the app, and through a Gateway."""

import asyncio
import json
import os
import time
import warnings
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from botocore.exceptions import NoCredentialsError
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from agent import api, routes
from agent import gateway as gateway_route
from agent.direct import Direct
from agent.gateway import Gateway
from agent.tests.servers import answered, read
from agent.tests.stubs import calls, claim_agent, decision, script, work_claim
from backend.tests.stubs import start_evaluation

TAXI = {"description": "Taxi", "amount": 420, "kind": "expense"}
APP = "undercover-app___"


def whole_claim():
    """A script that uses each of the app's tools, and approves the claim."""
    looks = [
        {"name": name, "args": {}, "id": name}
        for name in ("get_claim", "get_policy", "get_claim_history")
    ]
    claimed = {"benefit": "trip_delay", "lines": [TAXI]}
    return script(
        AIMessage(content="", tool_calls=looks),
        calls("calculate_payout", claimed, "4"),
        calls("record_decision", decision("approve", 0), "5"),
        calls("record_decision", decision("approve", 420), "6"),
    )


def lookups():
    """A script that uses each of the context layer's tools, one refused."""
    asked = [
        ("lookup_term", {"term": "UNATTENDED"}),
        ("describe_fields", {"record": "claim"}),
        ("get_plan", {"plan": "premium"}),
        ("get_claim_rules", {}),
        ("search_reference_data", {"query": "Lisbon strike"}),
        ("search_documents", {"query": "wild animal"}),
        ("read_section", {"document": "claims_manual", "number": 7}),
        ("read_section", {"document": "claims_manual", "number": 15}),
    ]
    replies = [calls(name, args, str(n)) for n, (name, args) in enumerate(asked)]
    return script(*replies, calls("record_decision", decision("decline", 0), "d"))


def approve(payout):
    return script(calls("record_decision", decision("approve", payout), "1"))


def steps(backend, claim_id="CLM-1001"):
    return backend.get(f"/api/claims/{claim_id}/steps").json()


def claim(backend, claim_id="CLM-1001"):
    return backend.get(f"/api/claims/{claim_id}").json()


def raise_limit(backend, limit):
    values = backend.get("/api/settings").json()["values"]
    backend.put("/api/settings", json=values | {"approval_limit": limit})


def answers(model):
    """What the model was told by each of its tools, without the times in a record."""
    told = {}
    for message in model.seen[-1]:
        if message.type == "tool":
            told[message.tool_call_id] = message.text
    return told


def test_the_gateway_works_a_claim_from_its_first_read_to_its_payment(gateway, backend):
    line = work_claim("CLM-1001", claim_agent(whole_claim()))
    assert line == "CLM-1001: approve $420.00, paid"
    # The model asked for the first three at once, so they come in any order.
    names = [name.removeprefix(APP) for name, _ in gateway.calls]
    assert set(names[:3]) == {"get_claim", "get_policy", "get_claim_history"}
    assert names[3:] == [
        "calculate_payout",
        "record_decision",
        "record_decision",
        "pay_claim",
    ]
    assert all(name.startswith(APP) for name, _ in gateway.calls)
    assert gateway.calls[-1] == (
        f"{APP}pay_claim",
        {"claim_id": "CLM-1001", "amount": 420},
    )
    assert gateway.signatures
    scope = "/us-east-1/bedrock-agentcore/aws4_request"
    assert all(scope in signature for signature in gateway.signatures)
    named = {s["name"] for s in steps(backend) if s["name"]}
    assert named == {name for name, _ in gateway.calls}


def test_both_routes_tell_the_model_the_same(gateway, backend, monkeypatch):
    signed = whole_claim()
    work_claim("CLM-1001", claim_agent(signed))
    called = len(gateway.calls)
    gateway_route = Gateway(os.environ["UNDERCOVER_GATEWAY_URL"])
    monkeypatch.delenv("UNDERCOVER_GATEWAY_URL")
    direct = whole_claim()
    work_claim("CLM-1002", claim_agent(direct))
    assert len(gateway.calls) == called
    ours, theirs = answers(direct), answers(signed)
    assert ours["4"] == theirs["4"]
    assert ours["5"] == theirs["5"]
    assert json.loads(ours["5"])["refused_by"] == "app"
    direct_route = Direct(routes.LAPTOP)
    # The two worked different claims, so compare what each route reads on one.
    for operation, asked in (
        ("get_claim", {"claim_id": "CLM-1003"}),
        ("get_policy", {"policy_id": "POL-2001"}),
        ("get_claim_history", {"customer_id": "CUS-3001"}),
    ):
        assert direct_route.call_app(operation, asked) == gateway_route.call_app(
            operation, asked
        )


def test_the_context_layer_answers_the_same_on_both_routes(
    gateway, context_layer, backend, monkeypatch
):
    signed, direct = lookups(), lookups()
    work_claim("CLM-1001", claim_agent(signed))
    assert [name for name, _ in gateway.calls[:-1]] == [
        f"undercover-context___{call['name']}"
        for message in signed.seen[-1]
        for call in getattr(message, "tool_calls", [])
    ]
    monkeypatch.delenv("UNDERCOVER_GATEWAY_URL")
    work_claim("CLM-1002", claim_agent(direct))
    assert answers(direct) == answers(signed)
    assert json.loads(answers(direct)["7"]) == {
        "detail": "Section 15 of the claims manual not found",
        "refused_by": "context",
    }
    for claim_id, target in (("CLM-1001", "undercover-context___"), ("CLM-1002", "")):
        taken = steps(backend, claim_id)
        found = [step for step in taken if step["kind"] == "lookup"]
        assert len(found) == 7
        assert found[0]["name"] == f"{target}lookup_term"
        content = json.loads(found[0]["content"])
        assert content["asked"] == {"term": "UNATTENDED"}
        assert content["found"]["sources"][0]["file"] == "glossary.yaml"
        [refusal] = [step for step in taken if step["kind"] == "refusal"]
        assert refusal["name"] == f"{target}read_section"


def test_a_context_layer_that_is_away_is_tried_again(backend, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_CONTEXT", "http://127.0.0.1:1/mcp")
    with pytest.raises(httpx.ConnectError):
        routes.choose().call_context("get_claim_rules", {})


@pytest.mark.parametrize("on", ["direct", "gateway"])
def test_the_model_reads_the_claim_the_security_check_read(request, backend, on):
    if on == "gateway":
        request.getfixturevalue("gateway")
    copy = start_evaluation()["claims"][0]["claim_id"]
    model = script(calls("get_claim", {}, "1"), *approve(420).messages)
    work_claim(copy, claim_agent(model))
    checked = model.checked[0][1][1]
    assert model.seen[1][-1].text == checked
    assert "evaluation" not in checked


def test_a_tool_the_gateway_refuses_leaves_the_claim_going_on(gateway, backend):
    gateway.forbidden = {"get_policy"}
    model = script(calls("get_policy", {}, "1"), *approve(420).messages)
    line = work_claim("CLM-1001", claim_agent(model))
    assert line == "CLM-1001: approve $420.00, paid"
    refusal = read(model.seen[1][-1])
    assert refusal["refused_by"] == "gateway"
    assert refusal["detail"].startswith("Tool Execution Denied")
    [step] = [s for s in steps(backend) if s["kind"] == "refusal"]
    assert step["name"] == f"{APP}get_policy"
    assert json.loads(step["content"]) == refusal


def test_a_payment_the_gateway_refuses_waits_for_a_handler(gateway, backend):
    raise_limit(backend, 2000)
    line = work_claim("CLM-1001", claim_agent(approve(1500)))
    assert line == "CLM-1001: approve $1,500.00, waiting for sign-off"
    held = claim(backend)
    assert (held["status"], held["payment"]) == ("waiting_for_sign_off", None)
    assert held["decision"]["held_for"] == "gateway"
    last = steps(backend)[-1]
    assert (last["kind"], last["name"]) == ("refusal", f"{APP}pay_claim")
    assert json.loads(last["content"])["refused_by"] == "gateway"
    paid = backend.post("/api/claims/CLM-1001/sign-off").json()
    assert (paid["status"], paid["payment"]["amount"]) == ("decided", 1500)
    assert backend.post("/api/claims/CLM-1001/sign-off").status_code == 409


def test_a_gateway_that_is_away_leaves_the_payment_to_the_next_run(
    gateway, backend, monkeypatch
):
    saver, url = InMemorySaver(), "http://127.0.0.1:1/mcp"
    real_call = api.call

    def call(method, path, body=None):
        done = real_call(method, path, body)
        if body and body.get("kind") == "tool_result":
            monkeypatch.setattr(Gateway, "call", away)
        return done

    def away(self, name, arguments):
        self.url = url
        return real_through(self, name, arguments)

    real_through = Gateway.call
    monkeypatch.setattr(api, "call", call)
    line = work_claim("CLM-1001", claim_agent(approve(420), saver))
    assert "not paid yet, after an error: ConnectError" in line
    record = claim(backend)
    assert (record["status"], record["failures"]) == ("in_progress", 0)
    monkeypatch.setattr(api, "call", real_call)
    monkeypatch.setattr(Gateway, "call", real_through)
    line = work_claim("CLM-1001", claim_agent(script(), saver))
    assert line == "CLM-1001: approve $420.00, paid"


def test_a_gateway_that_takes_too_long_is_a_timeout(gateway, monkeypatch):
    gateway.wait = 0.5
    monkeypatch.setattr(api, "TIMEOUT", 0.1)
    with pytest.raises(httpx.TimeoutException):
        routes.choose().call_app("get_claim", {"claim_id": "CLM-1001"})


def test_a_call_leaves_the_main_threads_event_loop(gateway):
    with asyncio.Runner() as runner, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        asyncio.set_event_loop(runner.get_loop())
        routes.choose().call_app("get_claim", {"claim_id": "CLM-1001"})
        assert asyncio.get_event_loop() is runner.get_loop()
    asyncio.set_event_loop(None)


def test_an_answer_that_is_neither_a_success_nor_a_refusal_is_an_error(
    gateway, monkeypatch
):
    broken = answered("Server error: API request failed with status: 500 - {}", True)
    monkeypatch.setattr(gateway, "call_app", lambda *_: broken)
    with pytest.raises(RuntimeError, match="The Gateway couldn't call get_claim"):
        routes.choose().call_app("get_claim", {"claim_id": "CLM-1001"})


def test_the_gateway_needs_aws_credentials(gateway, backend, monkeypatch):
    monkeypatch.delenv("AWS_ACCESS_KEY_ID")
    with pytest.raises(NoCredentialsError):
        work_claim("CLM-1001", claim_agent(approve(420)))
    assert claim(backend)["failures"] == 0


def test_claim_agents_that_start_together_look_up_the_credentials_once(
    aws, monkeypatch
):
    looked_up, real = [], gateway_route.Signature

    def look_up():
        looked_up.append(1)
        time.sleep(0.05)
        return real()

    monkeypatch.setattr(gateway_route, "Signature", look_up)
    with ThreadPoolExecutor(25) as pool:
        made = list(pool.map(Gateway, ["https://gateway.test/mcp"] * 25))
    assert len(looked_up) == 1
    assert len({id(route.signature) for route in made}) == 1


def test_credentials_that_were_missing_are_looked_up_again(aws, monkeypatch):
    monkeypatch.delenv("AWS_ACCESS_KEY_ID")
    with pytest.raises(NoCredentialsError):
        Gateway("https://gateway.test/mcp")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "a-false-key")
    assert Gateway("https://gateway.test/mcp").signature.credentials


def test_the_apps_address_is_read_for_each_call(backend, monkeypatch):
    asked = []

    def answer(request):
        asked.append(str(request.url))
        return httpx.Response(200, json={})

    monkeypatch.setattr(
        api, "client", httpx.Client(transport=httpx.MockTransport(answer))
    )
    api.get_claim("CLM-1001")
    monkeypatch.setenv("UNDERCOVER_API", "https://app.lambda-url.test")
    api.get_claim("CLM-1001")
    assert asked == [
        "http://127.0.0.1:8000/api/claims/CLM-1001",
        "https://app.lambda-url.test/api/claims/CLM-1001",
    ]
