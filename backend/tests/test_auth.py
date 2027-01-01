import re
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from backend import auth
from backend.main import app
from backend.tests.stubs import (
    API_KEY,
    DANA,
    MARCUS,
    SUPABASE_URL,
    headers,
    sign_in,
    token,
)

# Who may call each operation, as docs/PLAN_SECURE.md lists them. An operation missing
# from here fails the tests below.
OPEN = {"health"}
AGENT_ONLY = {
    "add_improver_call",
    "add_model_call",
    "add_proposal",
    "add_step",
    "calculate_payout",
    "decide_proposal",
    "fail_claim",
    "finish_evaluation",
    "finish_round",
    "finish_run",
    "finish_work",
    "get_claim_history",
    "get_configuration",
    "get_round_brief",
    "get_run",
    "get_screening",
    "get_version",
    "hold_payment",
    "keep_claim",
    "pay_claim",
    "read_results",
    "record_decision",
    "settle_round",
    "start_claim",
    "start_dispatch",
    "start_evaluation",
    "start_round",
    "start_round_evaluation",
    "start_work",
    "stop_rounds",
    "stop_runs",
    "take_claim",
}
AGENT_OR_HANDLER = {"get_agent_api", "get_claim", "get_policy"}
HANDLER_ONLY = {
    "change_settings",
    "get_current_dispatch",
    "get_customer",
    "get_evaluation",
    "get_recipe_change",
    "get_settings",
    "get_signed_in_handler",
    "get_version_change",
    "list_claims",
    "list_evaluations",
    "list_models",
    "list_recipes",
    "list_rounds",
    "list_steps",
    "list_version_scores",
    "list_versions",
    "request_approval",
    "request_dispatch",
    "request_evaluation",
    "request_rejection",
    "request_round",
    "send_back_claim",
    "sign_off_claim",
    "stop_round",
}
WITH_KEY = {"X-API-Key": API_KEY}
WRONG_KEY = {"X-API-Key": "not-the-agents-key"}


def me(client, sent):
    return client.get("/api/me", headers={"Authorization": f"Bearer {sent}"})


def refused(sent):
    """The operations that answer 401 to a request with these headers and no body."""
    names = set()
    anyone = TestClient(app)
    for path, item in app.openapi()["paths"].items():
        for method, operation in item.items():
            filled = re.sub(r"{\w+}", "1", path)
            answer = anyone.request(method, filled, json={}, headers=sent)
            if answer.status_code == 401:
                names.add(operation["operationId"])
    return names


def test_every_operation_is_listed_once():
    listed = [*OPEN, *AGENT_ONLY, *AGENT_OR_HANDLER, *HANDLER_ONLY]
    paths = app.openapi()["paths"].values()
    assert sorted(listed) == sorted(
        operation["operationId"] for item in paths for operation in item.values()
    )


@pytest.mark.parametrize("sent", [{}, WRONG_KEY, {"X-API-Key": ""}])
def test_a_request_from_nobody_we_know_is_refused(client, sent):
    assert refused(sent) == AGENT_ONLY | AGENT_OR_HANDLER | HANDLER_ONLY


def test_the_key_never_stands_in_for_a_handler(client):
    assert refused(WITH_KEY) == HANDLER_ONLY


def test_a_handler_never_stands_in_for_the_agent(client):
    assert refused(headers(DANA)) == AGENT_ONLY
    assert refused(headers(DANA) | WRONG_KEY) == AGENT_ONLY


@pytest.mark.parametrize("key", [None, ""])
def test_with_no_key_set_only_handlers_get_in(client, monkeypatch, key):
    monkeypatch.delenv("UNDERCOVER_API_KEY")
    if key is not None:
        monkeypatch.setenv("UNDERCOVER_API_KEY", key)
    for sent in ({}, {"X-API-Key": ""}, WITH_KEY):
        assert refused(sent) == AGENT_ONLY | AGENT_OR_HANDLER | HANDLER_ONLY
    assert refused(headers(DANA)) == AGENT_ONLY
    queue = TestClient(app).get("/api/claims", headers=headers(DANA)).json()
    assert len(queue) == 26


def test_an_invalid_sign_in_is_refused(client):
    wrong = {"Authorization": "Bearer nonsense"}
    assert refused(wrong) == AGENT_ONLY | AGENT_OR_HANDLER | HANDLER_ONLY


def test_the_signed_in_handler(client):
    dana = client.get("/api/me").json()
    assert (dana["handler_id"], dana["can_approve_over_limit"]) == ("HND-01", True)
    marcus = sign_in(client, MARCUS).get("/api/me").json()
    assert (marcus["name"], marcus["can_approve_over_limit"]) == (
        "Marcus Oyelaran",
        False,
    )


@pytest.mark.parametrize(
    "wrong",
    [
        {"exp": datetime.now(UTC) - timedelta(minutes=1)},
        {"iat": datetime.now(UTC) + timedelta(minutes=5)},
        {"key": ec.generate_private_key(ec.SECP256R1())},
        {"aud": "anon"},
        {"iss": "https://another.supabase.test/auth/v1"},
    ],
)
def test_a_token_that_isnt_ours_is_refused(client, wrong):
    assert me(client, token(DANA, **wrong)).status_code == 401


def test_a_new_token_is_accepted_when_our_clock_is_a_little_behind(client):
    issued = datetime.now(UTC) + timedelta(seconds=5)
    assert me(client, token(DANA, iat=issued)).status_code == 200


def test_a_token_signed_with_our_public_key_as_a_secret_is_refused(client):
    said = {"iss": f"{SUPABASE_URL}/auth/v1", "aud": "authenticated", "email": DANA}
    forged = jwt.encode(said, "x" * 32, algorithm="HS256", headers={"kid": "test-key"})
    assert me(client, forged).status_code == 401


def test_someone_who_isnt_a_handler_is_refused(client):
    refused = me(client, token("someone@undercover.example"))
    assert refused.status_code == 403
    assert "isn't one of our claims handlers" in refused.json()["detail"]


def test_says_when_supabase_cant_be_reached(client, monkeypatch):
    def away(_):
        raise jwt.PyJWKClientConnectionError("Nobody is listening")

    auth.signing_keys.cache_clear()
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", away)
    answer = client.get("/api/me", headers=headers(DANA))
    assert (answer.status_code, "can't be reached" in answer.text) == (503, True)
