"""The agent when Lambda has no room for its calls, and answers them with a 429."""

import json
import threading

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from mcp.server.fastmcp.exceptions import ToolError
from sqlalchemy import update

from agent import api, dispatcher, routes
from agent.tests.servers import answered
from agent.tests.stubs import calls, claim_agent, decision, script, work_claim
from backend.db import engine
from backend.tables import claims
from backend.tests.stubs import start_dispatch

CLAIM = "CLM-1001"
NO_ROOM = {"Reason": "ConcurrentInvocationLimitExceeded", "message": "Rate Exceeded."}
# As the real Gateway worded them, on January 2, 2027.
OPENING = (
    "ValidationException - MCP server 'https://context.test/mcp' returned HTTP 429 to"
    " the initialize handshake."
)
CALLING = (
    "McpException - MCP invocation failed: Failed to send message:"
    " AggregateResponseEvent[responseInfo=ResponseInfo{statusCode=429,"
    f" version=HTTP_1_1}}, data={json.dumps(NO_ROOM)}]"
)
APP = f"Client error: API request failed with status: 429 - {json.dumps(NO_ROOM)}"
ALWAYS = 10_000


class Full:
    """Answers the first calls that match with a 429, in place of the real client."""

    def __init__(self, real, times, matching=""):
        self.real, self.left, self.matching = real, times, matching
        self.lock, self.turned_away = threading.Lock(), 0

    def request(self, method, url, **sent):
        with self.lock:
            full = self.left > 0 and self.matching in url
            if full:
                self.left -= 1
                self.turned_away += 1
        if full:
            return httpx.Response(429, json=NO_ROOM)
        return self.real.request(method, url, **sent)


@pytest.fixture
def fill(backend, monkeypatch):
    """Have Lambda turn away the app's first calls."""

    def start(times, matching=""):
        full = Full(api.client, times, matching)
        monkeypatch.setattr(api, "client", full)
        return full

    return start


def approve():
    return script(calls("record_decision", decision("approve", 420), "1"))


def test_a_call_is_made_again_until_there_is_room(fill):
    full = fill(5)
    assert api.get_claim(CLAIM)["claim_id"] == CLAIM
    assert full.turned_away == 5


def test_a_call_that_never_finds_room_is_busy_and_not_a_refusal(fill):
    full = fill(ALWAYS)
    with pytest.raises(api.Busy, match=f"no room for GET /claims/{CLAIM}"):
        api.get_claim(CLAIM)
    assert full.turned_away == 6


def test_a_claim_is_worked_through_a_busy_spell(fill):
    fill(5, "/steps")
    assert work_claim(CLAIM, claim_agent(approve())) == (
        f"{CLAIM}: approve $420.00, paid"
    )
    assert api.get_claim(CLAIM)["failures"] == 0


def test_a_refusal_that_isnt_the_apps_says_what_it_was(backend, monkeypatch):
    answer = httpx.MockTransport(lambda _: httpx.Response(403, json={"Message": "No"}))
    monkeypatch.setattr(api, "client", httpx.Client(transport=answer))
    with pytest.raises(RuntimeError, match="isn't the app's own: {'Message': 'No'}"):
        api.get_claim(CLAIM)


@pytest.mark.parametrize(
    ("matching", "status"),
    [(f"{CLAIM}/start", "waiting"), (f"{CLAIM}/steps", "in_progress")],
)
def test_a_claim_with_no_room_is_left_for_the_next_dispatch(
    fill, capsys, matching, status
):
    others = update(claims).where(claims.c.claim_id != CLAIM)
    with engine().begin() as db:
        db.execute(others.values(status="left_for_handler"))
    full, agent = fill(ALWAYS, matching), claim_agent(approve(), InMemorySaver())
    dispatcher.work_run(start_dispatch(1), agent)
    assert full.turned_away == 6 * dispatcher.TRIES
    assert f"{CLAIM}: left in progress, after Busy" in capsys.readouterr().out
    left = api.get_claim(CLAIM)
    assert (left["status"], left["failures"]) == (status, 0)
    full.left = 0
    dispatcher.work_run(start_dispatch(1), agent)
    done = api.get_claim(CLAIM)
    assert (done["status"], done["failures"]) == ("decided", 0)
    assert done["payment"]["amount"] == 420


@pytest.mark.parametrize("said", [OPENING, CALLING])
def test_the_gateway_asks_a_busy_context_layer_again(gateway, monkeypatch, said):
    real, turned_away = gateway.context.call_tool, []

    async def call_tool(tool, arguments):
        if len(turned_away) < 2:
            turned_away.append(tool)
            raise ToolError(said)
        return await real(tool, arguments)

    monkeypatch.setattr(gateway.context, "call_tool", call_tool)
    found = routes.choose().call_context("get_claim_rules", {})
    assert found["sources"]
    assert len(gateway.calls) == 3


def test_the_gateway_pays_once_when_the_app_was_busy(gateway, backend, monkeypatch):
    real, turned_away = gateway.call_app, []

    def call_app(operation, arguments):
        if operation == "pay_claim" and len(turned_away) < 2:
            turned_away.append(operation)
            return answered(APP, failed=True)
        return real(operation, arguments)

    monkeypatch.setattr(gateway, "call_app", call_app)
    line = work_claim(CLAIM, claim_agent(approve()))
    assert line == f"{CLAIM}: approve $420.00, paid"
    steps = backend.get(f"/api/claims/{CLAIM}/steps").json()
    assert "refusal" not in {step["kind"] for step in steps}


def test_a_gateway_that_stays_busy_is_not_a_refusal(gateway, monkeypatch):
    monkeypatch.setattr(gateway, "call_app", lambda *_: answered(APP, failed=True))
    with pytest.raises(api.Busy, match="no room for undercover-app___get_claim"):
        routes.choose().call_app("get_claim", {"claim_id": CLAIM})
    assert len(gateway.calls) == 6
