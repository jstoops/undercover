"""The document the Gateway makes the claim agent's tools from."""

import json

import pytest
from fastapi.testclient import TestClient

from backend.agent_api import OPERATIONS
from backend.main import app
from backend.tests.stubs import API_KEY, DANA, headers

INPUTS = {
    "get_claim": {"claim_id"},
    "get_policy": {"policy_id"},
    "get_claim_history": {"customer_id"},
    "search_documents": {"query"},
    "read_section": {"document", "number"},
    "calculate_payout": {"claim_id", "benefit", "lines", "paid_by_others"},
    "record_decision": {"claim_id", "decision", "payout", "reason", "section"},
    "pay_claim": {"claim_id", "amount"},
}


@pytest.fixture
def document(client):
    return client.get("/api/agent/openapi.json").json()


def operations(document):
    """Each operation, with the schemas of its inputs."""
    for path in document["paths"].values():
        for operation in path.values():
            inputs = {p["name"]: p["schema"] for p in operation.get("parameters", [])}
            if body := operation.get("requestBody"):
                name = body["content"]["application/json"]["schema"]["$ref"]
                schemas = document["components"]["schemas"]
                inputs |= schemas[name.rsplit("/", 1)[-1]]["properties"]
            yield operation, inputs


def test_exactly_the_agents_operations_and_their_inputs(document):
    assert {o["operationId"]: set(i) for o, i in operations(document)} == INPUTS
    assert set(INPUTS) == OPERATIONS


def test_each_operation_is_described_as_the_app_describes_it(document):
    described = {
        operation["operationId"]: operation["description"]
        for path in app.openapi()["paths"].values()
        for operation in path.values()
    }
    for operation, _ in operations(document):
        assert operation["description"] == described[operation["operationId"]]


def test_no_address_and_nothing_about_the_key(document):
    assert "servers" not in document
    text = json.dumps(document)
    assert "security" not in text
    assert "X-API-Key" not in text


def test_no_input_uses_what_the_gateway_doesnt_support(document):
    schemas = document["components"]["schemas"]
    checked = [inputs for _, inputs in operations(document)] + [schemas["Line"]]
    for unsupported in ("anyOf", "oneOf", "allOf"):
        assert unsupported not in json.dumps(checked)


def test_it_needs_the_key_or_a_sign_in(client):
    anyone, path = TestClient(app), "/api/agent/openapi.json"
    assert anyone.get(path).status_code == 401
    assert anyone.get(path, headers={"X-API-Key": API_KEY}).status_code == 200
    assert anyone.get(path, headers=headers(DANA)).status_code == 200
