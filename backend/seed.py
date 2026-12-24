"""Reset the database from UnderCover's records in data/: uv run -m backend.seed"""

import json
from typing import Any

from sqlalchemy import Connection, Engine, MetaData, Table, insert
from sqlalchemy.schema import CreateSchema

from backend import tables
from backend.db import DATA, SCHEMA, engine
from backend.models import ClaimSet

RECORDS = {
    "customers": tables.customers,
    "policies": tables.policies,
    "claims": tables.claims,
    "handlers": tables.handlers,
    "evals/held_out_claims": tables.held_out_claims,
}
# The handlers' decisions, which only evaluations.py reads, by the set they are for.
DECISIONS: dict[str, ClaimSet] = {
    "evals/decisions": "evaluation",
    "evals/held_out_decisions": "held_out",
}


def load(name: str) -> list[dict[str, Any]]:
    """Read one of the JSON records in data/."""
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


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
            counts[name] = insert_records(db, table, load(name))
        for name, claim_set in DECISIONS.items():
            rows = [record | {"claim_set": claim_set} for record in load(name)]
            counts[name] = insert_records(db, tables.handler_decisions, rows)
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
