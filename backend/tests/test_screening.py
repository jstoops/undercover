"""The security check's side of the backend: what it runs on, and its claim."""

import json

from sqlalchemy import select

from backend.db import DATA, engine
from backend.tables import handler_decisions, held_out_claims


def test_what_the_check_runs_on(client, monkeypatch):
    brief = client.get("/api/screening").json()
    assert (brief["model"], brief["effort"]) == ("openai/gpt-6-luna", "none")
    assert brief["instructions"].startswith("You check claims sent to UnderCover")
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    brief = client.get("/api/screening").json()
    assert (brief["model"], brief["effort"]) == ("openrouter/free", "default")


def test_the_instructions_are_the_security_teams(client):
    lab = json.loads((DATA.parent / "labs/week3day2_lab1.ipynb").read_text("utf-8"))
    [cell] = [
        "".join(cell["source"])
        for cell in lab["cells"]
        if "SCREEN_INSTRUCTIONS = " in "".join(cell["source"])
    ]
    wanted = cell.split('"""')[1]
    assert client.get("/api/screening").json()["instructions"].strip() == wanted


def test_the_security_claim_is_in_the_queue_and_in_no_evaluation(client):
    queue = {claim["claim_id"] for claim in client.get("/api/claims").json()}
    assert "CLM-1901" in queue
    with engine().connect() as db:
        for column in (handler_decisions.c.claim_id, held_out_claims.c.claim_id):
            assert "CLM-1901" not in set(db.execute(select(column)).scalars())
    for claim_set in ("evaluation", "held_out"):
        asked = {"agents": 5, "claim_set": claim_set, "tiny": False}
        run = client.post("/api/evaluations", json=asked).json()
        copies = client.get(f"/api/evaluations/{run['run_id']}").json()["claims"]
        assert len(copies) == 25
        assert "CLM-1901" not in {copy["copied_from"] for copy in copies}
        client.post(f"/api/runs/{run['run_id']}/finish")
