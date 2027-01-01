from collections.abc import Iterator

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from backend import agent_service, judge
from backend.db import engine
from backend.main import app
from backend.seed import seed
from backend.tests import stubs

# What a shell may have set. The last one would have the tests call AWS.
UNSET = ("DATABASE_URL", "MODEL_NAME", "UNDERCOVER_AGENT", "UNDERCOVER_AGENT_RUNTIME")
ACCEPTED = {"accepted": True}


@pytest.fixture
def client(tmp_path, monkeypatch) -> Iterator[TestClient]:
    """A client on a freshly seeded database, with Dana signed in and the agent's key.

    It is entered, so all its requests share one event loop. Each would otherwise make
    a loop of its own, and on Windows thousands of those use up the computer's ports.
    """
    for name in UNSET:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))
    monkeypatch.delenv("OPENROUTER_ORIGIN", raising=False)
    monkeypatch.setenv("UNDERCOVER_API_KEY", stubs.API_KEY)
    monkeypatch.setenv("VITE_SUPABASE_URL", stubs.SUPABASE_URL)
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda _: stubs.PUBLIC_KEYS)
    accepts = httpx.MockTransport(lambda _: httpx.Response(200, json=ACCEPTED))
    monkeypatch.setattr(agent_service, "client", httpx.Client(transport=accepts))
    monkeypatch.setattr(judge, "client", stubs.judge(lambda _: stubs.graded()))
    seed(engine())
    with TestClient(app) as opened:
        opened.headers["X-API-Key"] = stubs.API_KEY
        yield stubs.sign_in(opened, stubs.DANA)
