import httpx
import pytest
from fastapi.testclient import TestClient

from backend import agent_service
from backend.db import engine
from backend.main import app
from backend.seed import seed


@pytest.fixture
def client(tmp_path, monkeypatch) -> TestClient:
    """A client for the backend on a freshly seeded database of its own."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))
    accepts = httpx.MockTransport(lambda request: httpx.Response(202))
    monkeypatch.setattr(agent_service, "client", httpx.Client(transport=accepts))
    seed(engine())
    return TestClient(app)
