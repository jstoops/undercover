"""The connection to UnderCover's database: Supabase, or a SQLite file."""

import json
import os
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from anyio import CapacityLimiter
from anyio.lowlevel import RunVar
from fastapi import Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import Connection, Engine, RowMapping, Select, create_engine
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SCHEMA = "undercover"
MAX_CONNECTIONS = 4
# Replacing old connections finds a dead one without a round trip on every request.
RECYCLE_SECONDS = 240


def read_json(name: str) -> Any:
    """Read one of UnderCover's files in data/."""
    return json.loads((DATA / name).read_text(encoding="utf-8"))


connections: RunVar[CapacityLimiter] = RunVar("connections")


def database_url() -> str:
    """Return DATABASE_URL, or the SQLite file: UNDERCOVER_DB or undercover.db."""
    path = os.getenv("UNDERCOVER_DB", str(ROOT / "undercover.db"))
    return os.getenv("DATABASE_URL") or f"sqlite:///{path}"


@lru_cache
def connect(url: str) -> Engine:
    """Open a database; on Postgres, all our tables are in a schema of their own."""
    if url.startswith("sqlite"):
        return create_engine(url)
    schema = {"options": f"-c search_path={SCHEMA}"}
    if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
        # Every copy of the function would keep its connections. The transaction
        # pooler it goes through doesn't support prepared statements.
        unprepared = schema | {"prepare_threshold": None}
        return create_engine(url, connect_args=unprepared, poolclass=NullPool)
    return create_engine(
        url,
        connect_args=schema,
        pool_size=MAX_CONNECTIONS,
        max_overflow=0,
        pool_recycle=RECYCLE_SECONDS,
    )


def engine() -> Engine:
    """Return the database this process uses."""
    return connect(database_url())


def limiter() -> CapacityLimiter:
    """Return the event loop's limit on the requests that hold a connection."""
    limit = connections.get(None)
    if limit is None:
        limit = CapacityLimiter(MAX_CONNECTIONS)
        connections.set(limit)
    return limit


async def get_db() -> AsyncIterator[Connection]:
    """Give each request its own connection, waiting for one without a thread.

    Requests that waited in the thread pool could fill it, and leave no thread for
    the requests that hold the connections to finish on.
    """
    async with limiter():
        connection = await run_in_threadpool(engine().connect)
        try:
            yield connection
        finally:
            await run_in_threadpool(connection.close)


async def on_own_connection[*Given, T](
    work: Callable[[Connection, *Given], T], *given: *Given
) -> T:
    """Do one piece of work on a connection of its own, and let go of it at once.

    It is for a request that has more to do once it has used the database, such as
    asking the agent for something, so that waiting for it holds no connection.
    """

    def run() -> T:
        with engine().connect() as connection:
            return work(connection, *given)

    async with limiter():
        return await run_in_threadpool(run)


def get_statement_db(db: "Db") -> Connection:
    """Give a request a connection on which each statement stands on its own.

    It is for a request that only reads or makes one change. On Supabase it saves the
    round trips that open and close a transaction.
    """
    return db.execution_options(isolation_level="AUTOCOMMIT")


Db = Annotated[Connection, Depends(get_db)]
StatementDb = Annotated[Connection, Depends(get_statement_db)]


def one(db: Connection, query: Select[Any]) -> RowMapping | None:
    """Return the single row that matches, or None."""
    return db.execute(query).mappings().first()


def found(db: Connection, query: Select[Any], what: str) -> RowMapping:
    """Return the single row that matches, or answer 404."""
    row = one(db, query)
    if row is None:
        raise HTTPException(404, f"{what} not found")
    return row


def timestamp(when: datetime) -> str:
    """Write a time in UTC as our records do, to the millisecond, so they sort."""
    return when.isoformat(timespec="milliseconds")


def now() -> str:
    """Return the time now, as our records write it."""
    return timestamp(datetime.now(UTC))
