import pytest
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.postgres import PostgresSaver

from agent import harness


def payload(monkeypatch, **env):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    for name in ("MODEL_NAME", "OPENROUTER_IGNORE"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return harness.model()._get_request_payload([HumanMessage(content="Hi")])


def test_the_default_model(monkeypatch):
    request = payload(monkeypatch)
    assert request["model"] == "openai/gpt-6-luna"
    assert request["reasoning_effort"] == "low"
    assert request["extra_body"] == {"provider": {"ignore": ["wafer"]}}


def test_model_name(monkeypatch):
    request = payload(monkeypatch, MODEL_NAME="openrouter/free")
    assert request["model"] == "openrouter/free"
    assert "reasoning_effort" not in request
    assert request["extra_body"] == {"provider": {"ignore": ["wafer"]}}


def test_the_claims_share_four_connections_at_most(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@host:5432/postgres")
    pool = harness.connection_pool()
    assert (pool.max_size, pool.closed) == (4, True)
    savers = [PostgresSaver(pool) for _ in range(2)]
    assert savers[0].lock is not savers[1].lock


@pytest.mark.parametrize("model_name", ["", "openrouter/free"])
def test_providers_to_skip(monkeypatch, model_name):
    env = {"MODEL_NAME": model_name} if model_name else {}
    request = payload(monkeypatch, OPENROUTER_IGNORE="wafer, deepinfra", **env)
    assert request["extra_body"] == {"provider": {"ignore": ["wafer", "deepinfra"]}}
    request = payload(monkeypatch, OPENROUTER_IGNORE="", **env)
    assert "extra_body" not in request
