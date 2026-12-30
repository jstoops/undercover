"""The read-only records: policies, customers and documents."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from backend.auth import AGENT_ONLY, AGENT_OR_HANDLER, HANDLER_ONLY
from backend.db import StatementDb, found
from backend.documents import TITLES, Document, search, sections
from backend.models import Customer, Policy, PreviousClaim, Section, SectionMatch
from backend.tables import customers, policies

agent_routes = APIRouter(dependencies=AGENT_ONLY)
shared_routes = APIRouter(dependencies=AGENT_OR_HANDLER)
handler_routes = APIRouter(dependencies=HANDLER_ONLY)


@shared_routes.get("/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str, db: StatementDb) -> Policy:
    """Read a policy: its plan, add-ons, purchase date, trip and travelers."""
    query = select(policies).where(policies.c.policy_id == policy_id)
    return Policy.model_validate(dict(found(db, query, f"Policy {policy_id}")))


@handler_routes.get("/customers/{customer_id}", operation_id="get_customer")
def get_customer(customer_id: str, db: StatementDb) -> Customer:
    """Read a customer's name, customer-since date and earlier claims."""
    query = select(customers).where(customers.c.customer_id == customer_id)
    return Customer.model_validate(dict(found(db, query, f"Customer {customer_id}")))


@agent_routes.get("/customers/{customer_id}/claims", operation_id="get_claim_history")
def get_claim_history(customer_id: str, db: StatementDb) -> list[PreviousClaim]:
    """List a customer's earlier claims, with each one's outcome and amount paid."""
    return get_customer(customer_id, db).previous_claims


@agent_routes.get("/documents/search", operation_id="search_documents")
def search_documents(
    query: Annotated[str, Query(min_length=1, description="A word or phrase")],
) -> list[SectionMatch]:
    """Find the sections of the wording and the manual that mention a word or phrase."""
    return search(query)


@agent_routes.get(
    "/documents/{document}/sections/{number}", operation_id="read_section"
)
def read_section(document: Document, number: int) -> Section:
    """Read one section of the policy wording or the claims manual."""
    for section in sections(document):
        if section.number == number:
            return section
    raise HTTPException(404, f"Section {number} of the {TITLES[document]} not found")
