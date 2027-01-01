"""Reset the database from the records in data/ and context/: uv run -m backend.seed

The plans and the two documents are data governance's, in context/. Only seeding reads
that folder, which the deployed app doesn't have.
"""

from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import Connection, Engine, MetaData, Table, insert
from sqlalchemy.schema import CreateSchema

from backend import tables
from backend.db import ROOT, SCHEMA, engine, now, read_json
from backend.documents import TITLES
from backend.models import ClaimSet

RECORDS = {
    "customers": tables.customers,
    "policies": tables.policies,
    "claims": tables.claims,
    "handlers": tables.handlers,
    "evals/held_out_claims": tables.held_out_claims,
}
# The security team's claim joins the queue, without its handler's decision.
SECURITY_CLAIM = ("customers", "policies", "claims")
# The handlers' decisions, which only evaluations.py reads, by the set they are for.
DECISIONS: dict[str, ClaimSet] = {
    "evals/decisions": "evaluation",
    "evals/held_out_decisions": "held_out",
}


CONTEXT = ROOT / "context"
PAYOUT_RULES = ("plans", "deductible_applies_to", "add_ons")
INSTRUCTIONS = Path(__file__).parent / "instructions"
FIRST_MODEL = {"model": "openai/gpt-6-luna", "effort": "low"}


def load(name: str) -> list[dict[str, Any]]:
    """Read one of the JSON records in data/."""
    return read_json(f"{name}.json")


def context_rules() -> list[dict[str, Any]]:
    """Read the plans, the add-ons and what the deductible applies to."""
    plans = yaml.safe_load((CONTEXT / "plans.yaml").read_text(encoding="utf-8"))
    return [{"name": name, "rule": plans[name]} for name in PAYOUT_RULES]


def context_documents() -> list[dict[str, Any]]:
    """Read the wording and the manual, with the version in each one's front matter."""
    read = []
    for document in TITLES:
        text = (CONTEXT / f"{document}.md").read_text(encoding="utf-8")
        _, front_matter, body = text.split("---\n", 2)
        version = yaml.safe_load(front_matter)["version"]
        read.append({"document": document, "version": version, "text": body})
    return read


def starting_settings() -> dict[str, float]:
    """Return the settings the platform starts with."""
    limit = read_json("company.json")["payout_approval_limit"]
    return {"approval_limit": limit, **read_json("improvement.json")}


def add_first_versions(db: Connection) -> None:
    """Make version 1 of the settings, the configuration and the recipe."""
    settings = [
        {"name": name, "value": value, "changed_at": now()}
        for name, value in starting_settings().items()
    ]
    db.execute(insert(tables.setting_changes), settings)
    first = {"version": 1, "proposed_by": "UnderCover", "created_at": now()}
    agent = {
        "instructions": (INSTRUCTIONS / "claim.md").read_text(encoding="utf-8"),
        "reason": "The claim agent before the improver, at low reasoning effort.",
        "status": "kept",
        **FIRST_MODEL,
    }
    db.execute(insert(tables.versions).values(first | agent))
    recipe = {
        "recipe": (INSTRUCTIONS / "recipe.md").read_text(encoding="utf-8"),
        "reason": "The first recipe, which adds a rule for each mistake.",
    }
    db.execute(insert(tables.recipes).values(first | recipe))


def insert_records(db: Connection, table: Table, records: list[dict[str, Any]]) -> int:
    """Insert the columns we keep from some records, and return how many there were."""
    # A claim's status and failures start at the table's defaults.
    wanted = [column.name for column in table.c if column.default is None]
    db.execute(insert(table), [{k: r[k] for k in wanted if k in r} for r in records])
    return len(records)


def seed(database: Engine) -> dict[str, int]:
    """Recreate our tables with every claim waiting, and return what was loaded."""
    counts = {}
    with database.begin() as db:
        if database.dialect.name == "postgresql":
            db.execute(CreateSchema(SCHEMA, if_not_exists=True))
        # The old to-do lists refer to the runs, and aren't among our tables now.
        Table("todos", MetaData()).drop(db, checkfirst=True)
        tables.metadata.drop_all(db)
        tables.metadata.create_all(db)
        for name, table in RECORDS.items():
            added = load(f"security/{name}") if name in SECURITY_CLAIM else []
            counts[name] = insert_records(db, table, load(name) + added)
        for name, claim_set in DECISIONS.items():
            rows = [record | {"claim_set": claim_set} for record in load(name)]
            counts[name] = insert_records(db, tables.handler_decisions, rows)
        db.execute(insert(tables.payout_rules), context_rules())
        db.execute(insert(tables.documents), context_documents())
        db.execute(insert(tables.turns).values(turn_id=1))
        add_first_versions(db)
    return counts


def main() -> None:
    """Seed the database and say what was loaded."""
    database = engine()
    counts = seed(database)
    print(
        f"Seeded {database.url} with {counts['claims']} claims,"
        f" {counts['policies']} policies, {counts['customers']} customers"
        f" and {counts['handlers']} handlers, and for evaluations"
        f" {counts['evals/held_out_claims']} held-out claims and"
        f" {sum(counts[name] for name in DECISIONS)} handlers' decisions"
    )


if __name__ == "__main__":
    main()
