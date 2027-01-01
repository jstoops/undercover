from sqlalchemy import insert

from backend.configuration import diff
from backend.db import engine
from backend.seed import INSTRUCTIONS, seed
from backend.tables import recipes, versions
from backend.tests.stubs import start_dispatch

LAB_STEP = "For each of those claims, add a rule to the instructions"


def text(name):
    return (INSTRUCTIONS / name).read_text(encoding="utf-8")


def add_version(version, status="kept", based_on=1, instructions="Be fair.", **more):
    """Add a version as an approval does."""
    values = {
        "version": version,
        "instructions": instructions,
        "model": "openai/gpt-6-luna",
        "effort": "medium",
        "based_on": based_on,
        "reason": "Fewer mistakes.",
        "proposed_by": "The improver",
        "approved_by": "HND-01",
        "created_at": "2026-12-28T09:00:00.000+00:00",
        "status": status,
    }
    with engine().begin() as db:
        db.execute(insert(versions).values(values | more))


def test_version_1_is_the_claim_agent_as_it_was(client):
    current = client.get("/api/configuration").json()
    assert current.pop("instructions").startswith(text("claim.md"))
    assert current == {
        "version": 1,
        "model": "openai/gpt-6-luna",
        "effort": "low",
    }
    [listed] = client.get("/api/versions").json()
    assert listed["instructions"] == text("claim.md")
    assert (listed["status"], listed["based_on"], listed["approved_by"]) == (
        "kept",
        None,
        None,
    )
    [recipe] = client.get("/api/recipes").json()
    assert (recipe["version"], recipe["recipe"]) == (1, text("recipe.md"))
    assert LAB_STEP in recipe["recipe"]
    assert client.get("/api/versions/1/change").json() is None
    assert client.get("/api/recipes/1/change").json() is None
    assert client.get("/api/versions/9").status_code == 404
    assert client.get("/api/recipes/9/change").status_code == 404


def test_the_current_version_is_the_latest_one_kept(client):
    add_version(2)
    add_version(3, "rolled_back")
    add_version(4, "testing")
    assert client.get("/api/configuration").json()["version"] == 2
    listed = client.get("/api/versions").json()
    assert [v["version"] for v in listed] == [4, 3, 2, 1]
    assert listed[0]["approved_by"] == "Dana Whitfield"
    run = start_dispatch()
    assert (run["version"], run["effort"]) == (2, "medium")


def test_reseeding_goes_back_to_version_1(client):
    add_version(2)
    seed(engine())
    assert [v["version"] for v in client.get("/api/versions").json()] == [1]


def test_a_versions_change_is_from_the_version_it_was_built_from(client):
    add_version(2, "rolled_back", instructions="One.\nTwo.")
    add_version(3, instructions="One.\nThree.")
    add_version(4, based_on=3, instructions="One.\nFour.")
    change = client.get("/api/versions/4/change").json()
    assert change["compared_with"] == 3
    assert change["before"] == {"model": "openai/gpt-6-luna", "effort": "medium"}
    assert [(line["kind"], line["text"]) for line in change["lines"]] == [
        ("same", "One."),
        ("removed", "Three."),
        ("added", "Four."),
    ]


def test_a_recipes_change(client):
    with engine().begin() as db:
        added = {"version": 2, "based_on": 1, "reason": "r", "proposed_by": "p"}
        recipe = text("recipe.md") + "6. Rest.\n"
        db.execute(insert(recipes).values(recipe=recipe, created_at="now", **added))
    change = client.get("/api/recipes/2/change").json()
    assert [li["text"] for li in change["lines"] if li["kind"] != "same"] == [
        "6. Rest."
    ]


def test_a_diff_marks_each_line():
    before, after = "a\nb\nc", "a\nB\nc\nd"
    assert [(line.kind, line.text) for line in diff(before, after)] == [
        ("same", "a"),
        ("removed", "b"),
        ("added", "B"),
        ("same", "c"),
        ("added", "d"),
    ]
