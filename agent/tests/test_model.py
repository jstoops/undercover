import pytest
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.postgres import PostgresSaver

from agent import harness

LUNA = "openai/gpt-6-luna"


def payload(monkeypatch, model=LUNA, effort="low", **env):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    for name in ("OPENROUTER_IGNORE", "MAX_REPLY_TOKENS"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    made = harness.make_model(model, effort, harness.max_reply_tokens())
    return made._get_request_payload([HumanMessage(content="Hi")])


@pytest.mark.parametrize("effort", ["none", "low", "medium"])
def test_a_version_sends_its_model_and_effort(monkeypatch, effort):
    request = payload(monkeypatch, effort=effort)
    assert request["model"] == LUNA
    assert request["reasoning_effort"] == effort
    assert request["extra_body"] == {"provider": {"ignore": ["wafer"]}}


def test_the_default_effort_sends_none_at_all(monkeypatch):
    request = payload(monkeypatch, "openrouter/free", "default")
    assert request["model"] == "openrouter/free"
    assert "reasoning_effort" not in request
    assert request["extra_body"] == {"provider": {"ignore": ["wafer"]}}


@pytest.mark.parametrize(
    ("env", "most"),
    [({}, 8000), ({"MAX_REPLY_TOKENS": ""}, 8000), ({"MAX_REPLY_TOKENS": "500"}, 500)],
)
def test_the_cap_on_a_reply(monkeypatch, env, most):
    assert payload(monkeypatch, **env)["max_completion_tokens"] == most


def test_the_claims_share_four_connections_at_most(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@host:5432/postgres")
    pool = harness.connection_pool()
    assert (pool.max_size, pool.closed) == (4, True)
    savers = [PostgresSaver(pool) for _ in range(2)]
    assert savers[0].lock is not savers[1].lock


def test_providers_to_skip(monkeypatch):
    request = payload(monkeypatch, OPENROUTER_IGNORE="wafer, deepinfra")
    assert request["extra_body"] == {"provider": {"ignore": ["wafer", "deepinfra"]}}
    request = payload(monkeypatch, OPENROUTER_IGNORE="")
    assert "extra_body" not in request
