"""Stands in for Supabase Auth in the tests, which never reach it."""

import json
from datetime import UTC, datetime, timedelta

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

SUPABASE_URL = "https://project.supabase.test"
KEY_ID = "test-key"
DANA, MARCUS = "dana.whitfield@undercover.example", "marcus.oyelaran@undercover.example"

PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())
PUBLIC_KEYS = {
    "keys": [
        json.loads(ECAlgorithm.to_jwk(PRIVATE_KEY.public_key()))
        | {"kid": KEY_ID, "alg": "ES256", "use": "sig"}
    ]
}


def token(email, key=PRIVATE_KEY, **claims):
    """Sign a token as Supabase Auth does, with any of its claims changed."""
    said = {
        "iss": f"{SUPABASE_URL}/auth/v1",
        "aud": "authenticated",
        "exp": datetime.now(UTC) + timedelta(hours=1),
        "email": email,
    }
    return jwt.encode(said | claims, key, algorithm="ES256", headers={"kid": KEY_ID})


def headers(email):
    """The header that a signed-in handler's dashboard sends."""
    return {"Authorization": f"Bearer {token(email)}"}


def sign_in(client, email):
    """Make every later request from a client as this handler."""
    client.headers.update(headers(email))
    return client
