import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import (
    Column,
    ForeignKey,
    MetaData,
    Table,
    func,
    insert,
    inspect,
    select,
    update,
)

from backend import seed
from backend.db import DATA, database_url, engine
from backend.main import app
from backend.tables import claims, handler_decisions, held_out_claims, runs


@pytest.fixture
def database(tmp_path, monkeypatch):
    """An empty database file, not seeded yet."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))
    return engine()


def column(database, wanted):
    with database.connect() as db:
        return set(db.execute(select(wanted)).scalars())


def test_seed_loads_the_records(database):
    counts = seed.seed(database)
    assert counts == {
        "claims": 26,
        "policies": 51,
        "customers": 50,
        "handlers": 3,
        "evals/held_out_claims": 25,
        "evals/decisions": 25,
        "evals/held_out_decisions": 25,
    }


def test_seed_loads_only_the_queue(database):
    seed.seed(database)
    ids = column(database, claims.c.claim_id)
    queue = json.loads((DATA / "claims.json").read_text(encoding="utf-8"))
    labelled = {claim["claim_id"] for claim in queue}
    assert ids == labelled | {"CLM-1901"}
    held_out = column(database, held_out_claims.c.claim_id)
    assert (len(ids), len(held_out), ids & held_out) == (26, 25, set())
    assert column(database, handler_decisions.c.claim_id) == labelled | held_out
    assert column(database, claims.c.status) == {"waiting"}


def test_seed_resets_the_database(database):
    seed.seed(database)
    with database.begin() as db:
        db.execute(update(claims).values(status="decided", failures=1))
        run = {"kind": "dispatch", "agents": 3, "model": "m", "status": "x"}
        run |= {"version": 1, "effort": "low"}
        db.execute(insert(runs).values(started_at="y", heard_at="y", **run))
    seed.seed(database)
    assert column(database, claims.c.status) == {"waiting"}
    assert column(database, claims.c.failures) == {0}
    assert column(database, func.count(runs.c.run_id)) == {0}


def test_seed_drops_the_old_to_do_lists(database):
    seed.seed(database)
    old = MetaData()
    runs.to_metadata(old)
    Table("todos", old, Column("run_id", ForeignKey("runs.run_id"))).create(database)
    seed.seed(database)
    assert not inspect(database).has_table("todos")
    seed.seed(database)


def test_main_reports_what_it_loaded(database, capsys):
    seed.main()
    said = capsys.readouterr().out
    assert "26 claims, 51 policies, 50 customers and 3 handlers" in said
    assert "25 held-out claims and 50 handlers' decisions" in said


def test_startup_seeds_an_empty_database(database):
    with TestClient(app), database.connect() as db:
        assert db.execute(select(func.count()).select_from(claims)).scalar() == 26


def test_supabase_only_when_database_url_is_set(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@host:5432/postgres")
    supabase = engine()
    assert supabase.dialect.name == "postgresql"
    assert supabase.dialect.driver == "psycopg"
    assert "Pool size: 4" in supabase.pool.status()
    assert vars(supabase.pool)["_max_overflow"] == 0
    assert "secret" not in f"{supabase.url}"
    monkeypatch.setenv("DATABASE_URL", "")
    assert database_url().startswith("sqlite:///")
