"""Reset the database from UnderCover's records in data/: uv run -m backend.seed"""

import json
from typing import Any

from sqlalchemy import Engine, MetaData, Table, insert
from sqlalchemy.schema import CreateSchema

from backend import tables
from backend.db import DATA, SCHEMA, engine

RECORDS = {
    "customers": tables.customers,
    "policies": tables.policies,
    "claims": tables.claims,
    "handlers": tables.handlers,
}


def load(name: str) -> list[dict[str, Any]]:
    """Read one of the JSON records in data/."""
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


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
            # A claim's status and failures start at the table's defaults.
            wanted = [column.name for column in table.c if column.default is None]
            rows = [{k: v for k, v in r.items() if k in wanted} for r in load(name)]
            db.execute(insert(table), rows)
            counts[name] = len(rows)
    return counts


def main() -> None:
    """Seed the database and say what was loaded."""
    database = engine()
    counts = seed(database)
    print(
        f"Seeded {database.url} with {counts['claims']} claims,"
        f" {counts['policies']} policies, {counts['customers']} customers"
        f" and {counts['handlers']} handlers"
    )


if __name__ == "__main__":
    main()
