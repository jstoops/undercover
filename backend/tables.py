"""UnderCover's tables, written once for SQLite and Postgres."""

from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
)

metadata = MetaData()
MONEY = Numeric(12, 2, asdecimal=False)

customers = Table(
    "customers",
    metadata,
    Column("customer_id", String, primary_key=True),
    Column("name", String, nullable=False),
    Column("customer_since", String, nullable=False),
    Column("previous_claims", JSON, nullable=False),
)

policies = Table(
    "policies",
    metadata,
    Column("policy_id", String, primary_key=True),
    Column("customer_id", ForeignKey("customers.customer_id"), nullable=False),
    Column("plan", String, nullable=False),
    Column("add_ons", JSON, nullable=False),
    Column("purchased_on", String, nullable=False),
    Column("sold_through", String, nullable=False),
    Column("trip", JSON, nullable=False),
    Column("travelers", JSON, nullable=False),
    Column("status", String, nullable=False),
)


def claim_record() -> list[Column[Any]]:
    """Make the columns of a claim as the customer submitted it."""
    return [
        Column("claim_id", String, primary_key=True),
        Column("policy_id", ForeignKey("policies.policy_id"), nullable=False),
        Column("customer_id", ForeignKey("customers.customer_id"), nullable=False),
        Column("claim_type", String, nullable=False),
        Column("submitted_on", String, nullable=False),
        Column("incident_date", String, nullable=False),
        Column("incident_location", String, nullable=False),
        Column("summary", String, nullable=False),
        Column("story", String, nullable=False),
        Column("items", JSON, nullable=False),
        Column("amount_claimed", MONEY, nullable=False),
        Column("documents", JSON, nullable=False),
    ]


claims = Table(
    "claims",
    metadata,
    *claim_record(),
    Column("status", String, nullable=False, default="waiting"),
    Column("failures", Integer, nullable=False, default=0),
    Column("thread_id", String),
    Column("evaluation_id", ForeignKey("runs.run_id"), index=True),
)

held_out_claims = Table("held_out_claims", metadata, *claim_record())

handler_decisions = Table(
    "handler_decisions",
    metadata,
    Column("claim_id", String, primary_key=True),
    Column("claim_set", String, nullable=False),
    Column("tiny", Boolean, nullable=False),
    Column("decision", String, nullable=False),
    Column("payout", MONEY, nullable=False),
    Column("reason", String, nullable=False),
    Column("reference", String, nullable=False),
)

handlers = Table(
    "handlers",
    metadata,
    Column("handler_id", String, primary_key=True),
    Column("name", String, nullable=False),
    Column("role", String, nullable=False),
    Column("email", String, nullable=False, unique=True),
    Column("can_approve_over_limit", Boolean, nullable=False),
)

setting_changes = Table(
    "setting_changes",
    metadata,
    Column("change_id", Integer, primary_key=True),
    Column("name", String, nullable=False),
    Column("value", Float, nullable=False),
    Column("handler_id", ForeignKey("handlers.handler_id")),
    Column("changed_at", String, nullable=False),
)


def version_record() -> list[Column[Any]]:
    """Make the columns that a version of the configuration and of the recipe share."""
    return [
        Column("version", Integer, primary_key=True),
        Column("based_on", Integer),
        Column("reason", String, nullable=False),
        Column("proposed_by", String, nullable=False),
        Column("approved_by", ForeignKey("handlers.handler_id")),
        Column("created_at", String, nullable=False),
    ]


versions = Table(
    "versions",
    metadata,
    *version_record(),
    Column("instructions", String, nullable=False),
    Column("model", String, nullable=False),
    Column("effort", String, nullable=False),
    Column("status", String, nullable=False),
)

recipes = Table(
    "recipes",
    metadata,
    *version_record(),
    Column("recipe", String, nullable=False),
)

decisions = Table(
    "decisions",
    metadata,
    Column("claim_id", ForeignKey("claims.claim_id"), primary_key=True),
    Column("decision", String, nullable=False),
    Column("payout", MONEY, nullable=False),
    Column("reason", String, nullable=False),
    Column("policy_section", String, nullable=False),
    Column("approval_limit", MONEY, nullable=False),
    Column("decided_at", String, nullable=False),
)

sign_offs = Table(
    "sign_offs",
    metadata,
    Column("claim_id", ForeignKey("claims.claim_id"), primary_key=True),
    Column("handler_id", ForeignKey("handlers.handler_id"), nullable=False),
    Column("signed_off_at", String, nullable=False),
)

payments = Table(
    "payments",
    metadata,
    Column("claim_id", ForeignKey("claims.claim_id"), primary_key=True),
    Column("amount", MONEY, nullable=False),
    Column("paid_at", String, nullable=False),
    Column("signed_off_by", ForeignKey("handlers.handler_id")),
    Column("signed_off_at", String),
)

steps = Table(
    "steps",
    metadata,
    Column("step_id", Integer, primary_key=True),
    Column("claim_id", ForeignKey("claims.claim_id"), nullable=False, index=True),
    Column("thread_id", String, nullable=False),
    Column("kind", String, nullable=False),
    Column("name", String, nullable=False),
    Column("content", String, nullable=False),
    Column("created_at", String, nullable=False),
)

runs = Table(
    "runs",
    metadata,
    Column("run_id", Integer, primary_key=True),
    Column("kind", String, nullable=False),
    Column("claim_set", String),
    Column("tiny", Boolean),
    Column("agents", Integer, nullable=False),
    Column("version", ForeignKey("versions.version"), nullable=False),
    Column("model", String, nullable=False),
    Column("effort", String, nullable=False),
    Column("status", String, nullable=False),
    Column("started_at", String, nullable=False),
    Column("finished_at", String),
)

run_claims = Table(
    "run_claims",
    metadata,
    Column("run_id", ForeignKey("runs.run_id"), primary_key=True),
    Column("position", Integer, primary_key=True),
    Column("claim_id", ForeignKey("claims.claim_id"), nullable=False),
    Column("copied_from", String),
)

grades = Table(
    "grades",
    metadata,
    Column("claim_id", ForeignKey("claims.claim_id"), primary_key=True),
    Column("score", Float, nullable=False),
    Column("letter", String, nullable=False),
    Column("same_grounds", Float, nullable=False),
    Column("same_section", Float, nullable=False),
    Column("cost", Float, nullable=False),
)

work = Table(
    "work",
    metadata,
    Column("work_id", Integer, primary_key=True),
    Column("claim_id", ForeignKey("claims.claim_id"), nullable=False, index=True),
    Column("run_id", ForeignKey("runs.run_id"), index=True),
    Column("started_at", String, nullable=False),
    Column("finished_at", String),
    Column("seconds", Float),
)

model_calls = Table(
    "model_calls",
    metadata,
    Column("call_id", Integer, primary_key=True),
    Column("work_id", ForeignKey("work.work_id"), nullable=False, index=True),
    Column("tokens_in", Integer, nullable=False),
    Column("tokens_out", Integer, nullable=False),
    Column("cost", Float, nullable=False),
)
