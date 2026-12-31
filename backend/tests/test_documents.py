from pathlib import Path

from sqlalchemy import select

from backend import seed
from backend.db import engine
from backend.tables import documents
from context.documents import SECTIONS


def test_the_agents_instructions_end_with_the_contents(client):
    [version] = client.get("/api/versions").json()
    for path in ("/api/configuration", "/api/versions/1"):
        instructions = client.get(path).json()["instructions"]
        contents = instructions.removeprefix(version["instructions"])
        assert contents.startswith(
            "\n## Contents of the policy wording\n\n1. Your plan"
        )
        assert "## Contents of the claims manual\n\n1. " in contents
        assert "7. Interpretation notes" in contents
    assert "## Contents" not in version["instructions"]


def test_the_contents_are_the_context_layers_sections(client):
    listed = client.get("/api/configuration").json()["instructions"].splitlines()
    ours = listed[listed.index("## Contents of the policy wording") :]
    numbered = [line for line in ours if line[:1].isdigit()]
    assert numbered == [f"{section.number}. {section.title}" for section in SECTIONS]


def test_each_document_keeps_its_version_and_not_its_front_matter(client):
    with engine().connect() as db:
        held = {
            row["document"]: row for row in db.execute(select(documents)).mappings()
        }
    assert held["claims_manual"]["version"] == "2026.2"
    assert held["policy_wording"]["version"] == "2026.1"
    for row in held.values():
        assert row["text"].strip().startswith("# UnderCover")
        assert "reviewed:" not in row["text"]


def test_a_seeded_app_needs_no_context_folder(client, monkeypatch):
    monkeypatch.setattr(seed, "CONTEXT", Path("no-such-folder"))
    assert "Contents of" in client.get("/api/configuration").json()["instructions"]
    line = {"description": "Taxi", "amount": 80, "kind": "expense"}
    claimed = {
        "benefit": "trip_delay",
        "lines": [line | {"quantity": 1, "nights": 0, "hours": 0}],
        "paid_by_others": 0,
    }
    worked_out = client.post("/api/claims/CLM-1001/payout", json=claimed)
    assert worked_out.json()["payout"] == 80


def test_the_documents_are_no_longer_served(client):
    for path in ("search?query=animal", "claims_manual/sections/7"):
        assert client.get(f"/api/documents/{path}").status_code == 404
