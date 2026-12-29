import pytest

from backend.db import read_json
from backend.tests.stubs import MARCUS, sign_in
from backend.tests.test_workflow import approved, pay, sign_off


def values(client):
    return client.get("/api/settings").json()["values"]


def change(client, **wanted):
    return client.put("/api/settings", json=values(client) | wanted)


def test_the_settings_start_with_the_labs_values(client):
    expected = {"approval_limit": 1000, **read_json("improvement.json")}
    assert client.get("/api/settings").json() == {"values": expected, "changes": []}


def test_a_change_records_who_when_and_only_what_differs(client):
    changed = change(client, approval_limit=1500, grade_floor=1.2).json()
    assert changed["values"]["approval_limit"] == 1500
    latest = change(client, approval_limit=2000).json()
    assert latest == client.get("/api/settings").json()
    shown = [(c["name"], c["before"], c["value"]) for c in latest["changes"]]
    assert shown == [
        ("approval_limit", 1500, 2000),
        ("grade_floor", 1, 1.2),
        ("approval_limit", 1000, 1500),
    ]
    assert {c["changed_by"] for c in latest["changes"]} == {"Dana Whitfield"}
    assert all(c["changed_at"] for c in latest["changes"])
    assert len(change(client).json()["changes"]) == 3


def test_a_handler_who_cant_sign_off_cant_change_a_setting(client):
    before = client.get("/api/settings").json()
    sign_in(client, MARCUS)
    refused = change(client, approval_limit=5)
    assert refused.status_code == 403
    assert "Marcus Oyelaran can't do this" in refused.json()["detail"]
    assert client.get("/api/settings").json() == before


@pytest.mark.parametrize(
    "wrong",
    [
        {"approval_limit": -1},
        {"accuracy_floor": 1.1},
        {"grade_floor": 3.5},
        {"round_limit": 0},
        {"evaluation_agents": 26},
        {"evaluation_agents": 2.5},
    ],
)
def test_values_out_of_range_are_refused(client, wrong):
    assert change(client, **wrong).status_code == 422


def test_a_new_approval_limit_applies_to_the_next_decision(client):
    change(client, approval_limit=2000)
    assert approved(client, "CLM-1001", 1500).json()["status"] == "in_progress"
    assert pay(client, "CLM-1001", 1500).status_code == 200
    change(client, approval_limit=100)
    held = approved(client, "CLM-1002", 150).json()
    assert held["status"] == "awaiting_sign_off"
    assert held["decision"]["approval_limit"] == 100
    lines = [{"description": "Bill", "amount": 150, "quantity": 1, "kind": "expense"}]
    claimed = {
        "benefit": "trip_interruption",
        "lines": [lines[0] | {"nights": 0, "hours": 0}],
        "paid_by_others": 0,
    }
    payout = client.post("/api/policies/POL-2001/payout", json=claimed).json()
    assert payout["needs_sign_off"] is True


def test_a_held_payout_still_needs_its_sign_off_when_the_limit_rises(client):
    approved(client, "CLM-1003", 1500)
    change(client, approval_limit=5000)
    refused = pay(client, "CLM-1003", 1500)
    assert refused.status_code == 403
    assert "over $1,000.00" in refused.json()["detail"]
    assert sign_off(client, "CLM-1003").status_code == 200
    assert pay(client, "CLM-1003", 1500).status_code == 200


def test_a_payout_approved_under_the_old_limit_is_paid_when_it_falls(client):
    approved(client, "CLM-1001", 900)
    change(client, approval_limit=100)
    assert pay(client, "CLM-1001", 900).status_code == 200


def test_the_models_allowed(client):
    models = client.get("/api/models").json()
    assert [m["model"] for m in models] == [
        "openai/gpt-6-luna",
        "google/gemini-3.5-flash-lite",
        "deepseek/deepseek-v4.1-flash",
    ]
    assert models[0] == {
        "model": "openai/gpt-6-luna",
        "efforts": ["none", "low", "medium"],
        "price_in": 0.1,
        "price_out": 0.5,
    }


def test_model_name_is_the_only_model_allowed_and_is_free(client, monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert client.get("/api/models").json() == [
        {
            "model": "openrouter/free",
            "efforts": ["default"],
            "price_in": 0,
            "price_out": 0,
        }
    ]
    runs_on = client.get("/api/configuration").json()
    assert (runs_on["model"], runs_on["effort"]) == ("openrouter/free", "default")
