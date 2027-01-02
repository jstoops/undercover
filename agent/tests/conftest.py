import os

import pytest
from fastapi.testclient import TestClient
from tenacity import wait_none

from agent import api, dispatcher, harness
from agent import gateway as gateway_route
from agent.tests.servers import StandInGateway, serve
from backend.main import app
from context.server import build_server

SETTINGS = (
    "UNDERCOVER_API",
    "UNDERCOVER_GATEWAY_URL",
    "UNDERCOVER_CONTEXT",
    "UNDERCOVER_MEMORY_ID",
)
AWS = {
    "AWS_ACCESS_KEY_ID": "a-false-key",
    "AWS_SECRET_ACCESS_KEY": "a-false-secret",
    "AWS_DEFAULT_REGION": "us-east-1",
    "AWS_EC2_METADATA_DISABLED": "true",
}


@pytest.fixture(autouse=True)
def no_retry_waits(monkeypatch):
    monkeypatch.setattr(harness, "RETRY_DELAY", 0)
    monkeypatch.setattr(dispatcher, "FIRST_WAIT", 0)
    monkeypatch.setattr(api.ask_again, "wait", wait_none())


@pytest.fixture(autouse=True)
def stay(monkeypatch):
    """Keep an app that ends with work going from ending the tests with it."""
    monkeypatch.setattr(os, "_exit", lambda code: pytest.fail("It left"))


@pytest.fixture(autouse=True)
def direct_route(monkeypatch):
    """The direct route on the laptop, whatever is set where the tests run."""
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def backend(client, monkeypatch):
    """The backend the agent reaches, on the test's own database."""
    with TestClient(app, base_url=api.LAPTOP) as reached:
        monkeypatch.setattr(api, "client", reached)
        yield client


@pytest.fixture
def context_layer(monkeypatch):
    """The context layer, as npm run dev starts it but on a port of its own."""
    with serve(build_server(None).streamable_http_app()) as address:
        monkeypatch.setenv("UNDERCOVER_CONTEXT", f"{address}/mcp")
        yield


@pytest.fixture(autouse=True)
def new_signature():
    """Have each test look up AWS's credentials for itself."""
    gateway_route.make_signature.cache_clear()


@pytest.fixture
def aws(monkeypatch, tmp_path):
    """False credentials for AWS, in place of any on this computer."""
    for name, value in AWS.items():
        monkeypatch.setenv(name, value)
    for name in ("AWS_CONFIG_FILE", "AWS_SHARED_CREDENTIALS_FILE"):
        monkeypatch.setenv(name, str(tmp_path / "none"))
    for name in ("AWS_PROFILE", "AWS_SESSION_TOKEN"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def gateway(backend, aws, monkeypatch):
    """A stand-in Gateway in front of the backend, which the agent is set to use."""
    stand_in = StandInGateway()
    with serve(stand_in.app()) as address:
        monkeypatch.setenv("UNDERCOVER_GATEWAY_URL", f"{address}/mcp")
        yield stand_in
