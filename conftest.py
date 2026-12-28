import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from backend import agent_service, judge
from backend.db import engine
from backend.main import app
from backend.seed import seed
from backend.tests import stubs


@pytest.fixture
def client(tmp_path, monkeypatch) -> TestClient:
    """A client on a freshly seeded database of its own, with Dana signed in."""
    for name in ("DATABASE_URL", "MODEL_NAME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))
    monkeypatch.delenv("OPENROUTER_ORIGIN", raising=False)
    monkeypatch.setenv("VITE_SUPABASE_URL", stubs.SUPABASE_URL)
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda _: stubs.PUBLIC_KEYS)
    accepts = httpx.MockTransport(lambda request: httpx.Response(202))
    monkeypatch.setattr(agent_service, "client", httpx.Client(transport=accepts))
    monkeypatch.setattr(judge, "client", stubs.judge(lambda _: stubs.graded()))
    seed(engine())
    return stubs.sign_in(TestClient(app), stubs.DANA)
