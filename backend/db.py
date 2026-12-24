"""The connection to UnderCover's database: Supabase, or a SQLite file."""

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, HTTPException
from sqlalchemy import Connection, Engine, RowMapping, Select, create_engine

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SCHEMA = "undercover"
MAX_CONNECTIONS = 4


def database_url() -> str:
    """Return DATABASE_URL, or the SQLite file: UNDERCOVER_DB or undercover.db."""
    path = os.getenv("UNDERCOVER_DB", str(ROOT / "undercover.db"))
    return os.getenv("DATABASE_URL") or f"sqlite:///{path}"


@lru_cache
def connect(url: str) -> Engine:
    """Open a database; on Postgres, all our tables are in a schema of their own."""
    if url.startswith("sqlite"):
        return create_engine(url)
    return create_engine(
        url,
        connect_args={"options": f"-c search_path={SCHEMA}"},
        pool_size=MAX_CONNECTIONS,
        max_overflow=0,
        pool_pre_ping=True,
    )


def engine() -> Engine:
    """Return the database this process uses."""
    return connect(database_url())


def get_db() -> Iterator[Connection]:
    """Give each request its own connection."""
    with engine().connect() as connection:
        yield connection


Db = Annotated[Connection, Depends(get_db)]


def one(db: Connection, query: Select[Any]) -> RowMapping | None:
    """Return the single row that matches, or None."""
    return db.execute(query).mappings().first()


def found(db: Connection, query: Select[Any], what: str) -> RowMapping:
    """Return the single row that matches, or answer 404."""
    row = one(db, query)
    if row is None:
        raise HTTPException(404, f"{what} not found")
    return row


def now() -> str:
    """Return the time now, in UTC, to the millisecond."""
    return datetime.now(UTC).isoformat(timespec="milliseconds")
