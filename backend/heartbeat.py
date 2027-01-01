"""The agent's word that it is still working, and when its silence counts as stopped."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import Column, ColumnElement

from backend.db import timestamp

QUIET_AFTER = timedelta(minutes=5)


def quiet_before() -> str:
    """Return the time by which we must have heard from work that is still going."""
    return timestamp(datetime.now(UTC) - QUIET_AFTER)


def is_heard(heard_at: str | None) -> bool:
    """Say whether the agent's last word on some work is recent enough to count."""
    return heard_at is not None and heard_at >= quiet_before()


def heard(heard_at: Column[str]) -> ColumnElement[bool]:
    """Match the records whose work we have heard about lately, as is_heard does."""
    return heard_at >= quiet_before()
