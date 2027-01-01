"""The app's two ways to ask the agent for work, and how each of them can end."""

import io
import json

import httpx
import pytest
from botocore import exceptions as aws
from botocore.response import StreamingBody

from backend import agent_service
from backend.agent_service import NotKnown, NotTaken, ask
from backend.tests.stubs import API_KEY

ARN = "arn:aws:bedrock-agentcore:us-east-1:123456789012:runtime/agent-abc"
PAYLOAD = {"operation": "work_run", "run_id": 1}


@pytest.fixture(params=["laptop", "runtime"])
def route(request, client, monkeypatch):
    """One of the two routes, which gives an answer, its parts or an error."""
    asked = []

    class Route:
        name = request.param

        def answers(self, *, body=None, error=None, status=200, short=False):
            """Set what comes back, for the next payloads."""
            self.body = b"" if body is None else json.dumps(body).encode()
            self.error, self.status, self.short = error, status, short

        def asked(self):
            return asked

    made = Route()

    def handle(sent):
        asked.append(json.loads(sent.content))
        if made.error:
            raise made.error
        if made.short:
            raise httpx.RemoteProtocolError("It was cut off")
        return httpx.Response(made.status, content=made.body)

    class Runtime:
        def invoke_agent_runtime(self, *, payload, **_):
            asked.append(json.loads(payload))
            if made.error:
                raise made.error
            if made.status >= 400:
                raise aws.ClientError({"Error": {"Code": "RuntimeClientError"}}, "I")
            length = len(made.body) + (5 if made.short else 0)
            return {"response": StreamingBody(io.BytesIO(made.body), length)}

    if request.param == "runtime":
        monkeypatch.setenv("UNDERCOVER_AGENT_RUNTIME", ARN)
        monkeypatch.setattr(agent_service, "runtime_client", Runtime)
    else:
        stub = httpx.Client(transport=httpx.MockTransport(handle))
        monkeypatch.setattr(agent_service, "client", stub)
    return made


def test_work_the_agent_takes(route):
    route.answers(body={"accepted": True})
    ask("work_run", run_id=1)
    assert route.asked() == [PAYLOAD]


def test_a_refusal_is_passed_on(route):
    route.answers(body={"refused": "Claim CLM-1003 isn't paused"})
    with pytest.raises(NotTaken) as refused:
        ask("work_run", run_id=1)
    assert (refused.value.status_code, refused.value.detail) == (
        409,
        "Claim CLM-1003 isn't paused",
    )


def test_an_error_answer_means_nothing_started(route):
    for status in (400, 401, 500, 502):
        route.answers(body={"error": "No"}, status=status)
        with pytest.raises(NotTaken) as failed:
            ask("work_run", run_id=1)
        assert (failed.value.status_code, failed.value.detail) == (
            502,
            "The agent couldn't start the work",
        )


NEVER_SENT = {
    "laptop": [
        httpx.ConnectError("Nobody is listening"),
        httpx.ConnectTimeout("Nobody answered"),
    ],
    "runtime": [
        aws.EndpointConnectionError(endpoint_url="https://aws.test"),
        aws.ConnectTimeoutError(endpoint_url="https://aws.test"),
        aws.NoCredentialsError(),
    ],
}
MAY_HAVE_STARTED = {
    "laptop": [
        httpx.ReadTimeout("No answer in time"),
        httpx.WriteError("It broke as it was sent"),
    ],
    "runtime": [
        aws.ReadTimeoutError(endpoint_url="https://aws.test"),
        aws.ConnectionClosedError(endpoint_url="https://aws.test"),
    ],
}


def test_an_agent_that_was_never_reached(route):
    for error in NEVER_SENT[route.name]:
        route.answers(error=error)
        with pytest.raises(NotTaken) as away:
            ask("work_run", run_id=1)
        assert (away.value.status_code, away.value.detail) == (
            503,
            "The agent isn't running",
        )


def test_an_app_without_the_agents_key_sends_nothing(client, monkeypatch):
    monkeypatch.delenv("UNDERCOVER_API_KEY")
    with pytest.raises(NotTaken, match="503"):
        ask("work_run", run_id=1)


def test_a_timeout_may_have_started_the_work(route):
    for error in MAY_HAVE_STARTED[route.name]:
        route.answers(error=error)
        with pytest.raises(NotKnown) as lost:
            ask("work_run", run_id=1)
        assert lost.value.status_code == 504
        assert "Reload the page" in lost.value.detail


@pytest.mark.parametrize("answer", [{"body": {"accepted": True}, "short": True}, {}])
def test_an_answer_that_was_cut_off_may_have_started_the_work(route, answer):
    route.answers(**answer)
    with pytest.raises(NotKnown):
        ask("work_run", run_id=1)


def test_the_laptops_key_address_and_time_limit(client, monkeypatch):
    sent = []

    def handle(request):
        sent.append(request)
        return httpx.Response(200, json={"accepted": True})

    assert agent_service.TIMEOUT == 10
    stub = httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(agent_service, "client", stub)
    for address in ("", "http://agent.test"):
        monkeypatch.setenv("UNDERCOVER_AGENT", address)
        ask("work_run", run_id=1)
    assert [str(request.url) for request in sent] == [
        "http://127.0.0.1:8080/invocations",
        "http://agent.test/invocations",
    ]
    assert {request.headers["Authorization"] for request in sent} == {
        f"Bearer {API_KEY}"
    }


def test_each_runtime_call_has_a_session_of_its_own_and_one_attempt(monkeypatch):
    monkeypatch.setenv("UNDERCOVER_AGENT_RUNTIME", ARN)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-west-2")
    agent_service.runtime_client.cache_clear()
    made = agent_service.runtime_client()
    config = made.meta.config
    assert made.meta.region_name == "us-west-2"
    assert config.retries["total_max_attempts"] == 1
    assert (config.connect_timeout, config.read_timeout) == (5, 20)
    called = []

    def invoke(**given):
        called.append(given)
        return {"response": io.BytesIO(b'{"accepted": true}')}

    monkeypatch.setattr(made, "invoke_agent_runtime", invoke)
    ask("work_run", run_id=1)
    ask("work_run", run_id=1)
    agent_service.runtime_client.cache_clear()
    sessions = {call.pop("runtimeSessionId") for call in called}
    assert len(sessions) == 2
    assert min(map(len, sessions)) >= 33
    assert [json.loads(call.pop("payload")) for call in called] == [PAYLOAD] * 2
    assert called == [{"agentRuntimeArn": ARN}] * 2
