"""The API document of the claim agent's own operations, which the Gateway reads."""

from typing import Any

from fastapi import APIRouter, Request
from fastapi.openapi.utils import get_openapi
from fastapi.routing import iter_route_contexts

from backend.auth import AGENT_OR_HANDLER

# The Gateway makes a tool of every operation in the document, so nothing else goes in.
OPERATIONS = {
    "get_claim",
    "get_policy",
    "get_claim_history",
    "search_documents",
    "read_section",
    "calculate_payout",
    "record_decision",
    "pay_claim",
}

shared_routes = APIRouter(dependencies=AGENT_OR_HANDLER)


@shared_routes.get("/agent/openapi.json", operation_id="get_agent_api")
def get_agent_api(request: Request) -> dict[str, Any]:
    """Read the OpenAPI document of the claim agent's operations alone."""
    routes = [
        context
        for context in iter_route_contexts(request.app.routes)
        if getattr(context, "operation_id", None) in OPERATIONS
    ]
    document = get_openapi(
        title="The UnderCover claim agent's tools", version="1", routes=routes
    )
    # The Gateway sends the key itself, and doesn't support a document's security.
    del document["components"]["securitySchemes"]
    for path in document["paths"].values():
        for operation in path.values():
            del operation["security"]
    return document
