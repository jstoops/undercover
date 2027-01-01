"""The versions of the claim agent's configuration and of the improver's recipe.

A version's scores are never here: the claim agent reads its version from this module.
"""

from difflib import SequenceMatcher
from typing import Any

from fastapi import APIRouter
from sqlalchemy import (
    Connection,
    RowMapping,
    Select,
    delete,
    func,
    insert,
    select,
    update,
)

from backend.auth import AGENT_ONLY, HANDLER_ONLY
from backend.db import StatementDb, found
from backend.documents import contents
from backend.models import (
    Configuration,
    ConfigurationChange,
    DiffLine,
    ModelChoice,
    ProposalKind,
    Recipe,
    TextChange,
    Version,
    VersionStatus,
)
from backend.settings import runs_on
from backend.tables import handlers, recipes, versions

VERSIONS = select(versions, handlers.c.name.label("approved_by_name")).outerjoin(
    handlers, versions.c.approved_by == handlers.c.handler_id
)
RECIPES = select(recipes, handlers.c.name.label("approved_by_name")).outerjoin(
    handlers, recipes.c.approved_by == handlers.c.handler_id
)

agent_routes = APIRouter(dependencies=AGENT_ONLY)
handler_routes = APIRouter(dependencies=HANDLER_ONLY)


def as_version(row: RowMapping) -> Version:
    """Read a version; with MODEL_NAME set, every version runs on that model."""
    choice = runs_on(ModelChoice(model=row["model"], effort=row["effort"]))
    return Version.model_validate(
        {**row, "approved_by": row["approved_by_name"], **choice.model_dump()}
    )


def as_recipe(row: RowMapping) -> Recipe:
    """Read a version of the recipe."""
    return Recipe.model_validate({**row, "approved_by": row["approved_by_name"]})


def current(query: Select[Any]) -> Select[Any]:
    """Narrow the versions to the current one: the latest that was kept."""
    kept = query.where(versions.c.status == "kept")
    return kept.order_by(versions.c.version.desc()).limit(1)


def current_version(db: Connection) -> Version:
    """Read the version that dispatches use."""
    return as_version(found(db, current(VERSIONS), "The current version"))


def load_version(db: Connection, version: int) -> Version:
    """Read a version in full, or answer 404."""
    wanted = VERSIONS.where(versions.c.version == version)
    return as_version(found(db, wanted, f"Version {version}"))


def load_recipe(db: Connection, version: int) -> Recipe:
    """Read a version of the recipe, or answer 404."""
    wanted = RECIPES.where(recipes.c.version == version)
    return as_recipe(found(db, wanted, f"Recipe version {version}"))


def diff(before: str, after: str) -> list[DiffLine]:
    """Mark each line of two texts as added, removed or in both."""
    old, new = before.splitlines(), after.splitlines()
    lines = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(
        None, old, new, autojunk=False
    ).get_opcodes():
        if tag == "equal":
            lines += [DiffLine(kind="same", text=text) for text in old[i1:i2]]
        else:
            lines += [DiffLine(kind="removed", text=text) for text in old[i1:i2]]
            lines += [DiffLine(kind="added", text=text) for text in new[j1:j2]]
    return lines


def configuration_change(
    before: Configuration, after: ModelChoice, instructions: str
) -> ConfigurationChange:
    """Say what a version, or a proposal for one, changes from the one before it."""
    return ConfigurationChange(
        compared_with=before.version,
        lines=diff(before.instructions, instructions),
        before=ModelChoice(model=before.model, effort=before.effort),
        after=after,
    )


def recipe_change(before: Recipe, recipe: str) -> TextChange:
    """Say what a recipe, or a proposal for one, changes from the one before it."""
    return TextChange(compared_with=before.version, lines=diff(before.recipe, recipe))


def add_version(
    db: Connection, changed: ModelChoice, text: str, based_on: int, made: dict[str, Any]
) -> int:
    """Save an approved change as the next version, to be tested; return its number."""
    latest = db.execute(select(func.max(versions.c.version))).scalar_one()
    values = {
        "version": latest + 1,
        "instructions": text,
        "model": changed.model,
        "effort": changed.effort,
        "status": "testing",
        "based_on": based_on,
    }
    db.execute(insert(versions).values(values | made))
    return latest + 1


def add_recipe(db: Connection, recipe: str, based_on: int, made: dict[str, Any]) -> int:
    """Save an approved recipe as the next version of it, and return its number."""
    latest = db.execute(select(func.max(recipes.c.version))).scalar_one()
    values = {"version": latest + 1, "recipe": recipe, "based_on": based_on}
    db.execute(insert(recipes).values(values | made))
    return latest + 1


def remove_untried(db: Connection, kind: ProposalKind, version: int) -> None:
    """Take back a version or a recipe that nothing has used yet."""
    table = versions if kind == "change" else recipes
    db.execute(delete(table).where(table.c.version == version))


def set_version_status(db: Connection, version: int, status: VersionStatus) -> None:
    """Record where a version stands after its test, in the caller's transaction."""
    changed = update(versions).where(versions.c.version == version)
    db.execute(changed.values({"status": status}))


def latest_recipe(db: Connection) -> Recipe:
    """Read the recipe that the next round follows."""
    newest = RECIPES.order_by(recipes.c.version.desc()).limit(1)
    return as_recipe(found(db, newest, "The recipe"))


def for_the_agent(db: Connection, version: Version) -> Configuration:
    """Read a version as the claim agent does, with the documents' contents after it."""
    instructions = f"{version.instructions}\n{contents(db)}"
    return Configuration.model_validate(
        {**version.model_dump(), "instructions": instructions}
    )


@agent_routes.get("/configuration", operation_id="get_configuration")
def get_configuration(db: StatementDb) -> Configuration:
    """Read the claim agent's current version: its instructions, model and effort."""
    return for_the_agent(db, current_version(db))


@agent_routes.get("/versions/{version}", operation_id="get_version")
def get_version(version: int, db: StatementDb) -> Configuration:
    """Read one version of the claim agent: its instructions, model and effort."""
    return for_the_agent(db, load_version(db, version))


@handler_routes.get("/versions", operation_id="list_versions")
def list_versions(db: StatementDb) -> list[Version]:
    """List every version with its record, newest first."""
    newest = VERSIONS.order_by(versions.c.version.desc())
    return [as_version(row) for row in db.execute(newest).mappings()]


@handler_routes.get("/versions/{version}/change", operation_id="get_version_change")
def get_version_change(version: int, db: StatementDb) -> ConfigurationChange | None:
    """Read what a version changed from the one it was built from, if there was one."""
    after = load_version(db, version)
    if after.based_on is None:
        return None
    before = load_version(db, after.based_on)
    changed = ModelChoice(model=after.model, effort=after.effort)
    return configuration_change(before, changed, after.instructions)


@handler_routes.get("/recipes", operation_id="list_recipes")
def list_recipes(db: StatementDb) -> list[Recipe]:
    """List every version of the improver's recipe, newest first."""
    newest = RECIPES.order_by(recipes.c.version.desc())
    return [as_recipe(row) for row in db.execute(newest).mappings()]


@handler_routes.get("/recipes/{version}/change", operation_id="get_recipe_change")
def get_recipe_change(version: int, db: StatementDb) -> TextChange | None:
    """Read what a recipe changed from the one before it, if there was one."""
    after = load_recipe(db, version)
    if after.based_on is None:
        return None
    return recipe_change(load_recipe(db, after.based_on), after.recipe)
