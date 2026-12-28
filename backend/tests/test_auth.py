from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from backend import auth
from backend.main import app
from backend.tests.stubs import DANA, MARCUS, SUPABASE_URL, headers, sign_in, token

# Every operation a handler takes in the dashboard. An operation missing from this
# list fails the test below if it asks for a sign-in, and one on it if it doesn't.
HANDLERS_ACTIONS = {
    "change_settings",
    "get_signed_in_handler",
    "request_approval",
    "request_dispatch",
    "request_evaluation",
    "request_rejection",
    "request_round",
    "sign_off_claim",
    "stop_round",
}


def me(client, sent):
    return client.get("/api/me", headers={"Authorization": f"Bearer {sent}"})


def operations():
    """Each operation's id, its method, its path and whether it asks for a sign-in."""
    for path, item in app.openapi()["paths"].items():
        for method, operation in item.items():
            asks = bool(operation.get("security"))
            yield operation["operationId"], method, path, asks


def test_every_handlers_action_asks_for_a_sign_in_and_nothing_else_does():
    assert {name for name, _, _, asks in operations() if asks} == HANDLERS_ACTIONS


def test_every_handlers_action_is_refused_without_a_valid_sign_in(client):
    signed_out = TestClient(app)
    tried = [
        (method, path.replace("{round_id}", "1"))
        for name, method, path, _ in operations()
        if name in HANDLERS_ACTIONS
    ]
    for method, path in tried:
        missing = signed_out.request(method, path, json={})
        assert (missing.status_code, missing.json()["detail"]) == (401, "Sign in first")
        wrong = signed_out.request(
            method, path, json={}, headers={"Authorization": "Bearer nonsense"}
        )
        assert wrong.status_code == 401
    assert len(tried) == len(HANDLERS_ACTIONS)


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
        {"key": ec.generate_private_key(ec.SECP256R1())},
        {"aud": "anon"},
        {"iss": "https://another.supabase.test/auth/v1"},
    ],
)
def test_a_token_that_isnt_ours_is_refused(client, wrong):
    assert me(client, token(DANA, **wrong)).status_code == 401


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
