"""The platform's settings, who changed them, and the models the agent may use."""

import os

from fastapi import APIRouter
from sqlalchemy import Connection, insert, select

from backend.auth import HANDLER_ONLY, Senior
from backend.db import Db, StatementDb, now, read_json
from backend.models import (
    AllowedModel,
    ModelChoice,
    PlatformSettings,
    SettingChange,
    Settings,
)
from backend.tables import handlers, setting_changes

DEFAULT_EFFORT = "default"

CHANGES = (
    select(setting_changes, handlers.c.name.label("changed_by"))
    .outerjoin(handlers, setting_changes.c.handler_id == handlers.c.handler_id)
    .order_by(setting_changes.c.change_id)
)

handler_routes = APIRouter(dependencies=HANDLER_ONLY)


def only_model() -> str | None:
    """Return the model in MODEL_NAME, which is the only one used when it is set."""
    return os.getenv("MODEL_NAME") or None


def runs_on(choice: ModelChoice) -> ModelChoice:
    """Return what a model's work runs on: its choice, or MODEL_NAME when it is set."""
    only = only_model()
    return ModelChoice(model=only, effort=DEFAULT_EFFORT) if only else choice


def allowed_models() -> list[AllowedModel]:
    """Return the models the claim agent may use, with their efforts and prices."""
    only = only_model()
    if only:
        free = AllowedModel(
            model=only, efforts=[DEFAULT_EFFORT], price_in=0, price_out=0
        )
        return [free]
    return [AllowedModel.model_validate(model) for model in read_json("models.json")]


def current_settings(db: Connection) -> Settings:
    """Read the settings in force: the latest value of each."""
    rows = db.execute(CHANGES).mappings()
    return Settings.model_validate({row["name"]: row["value"] for row in rows})


def load_settings(db: Connection) -> PlatformSettings:
    """Read the settings in force, and each change a handler made, newest first."""
    values: dict[str, float] = {}
    changes = []
    for row in db.execute(CHANGES).mappings():
        if row["changed_by"]:
            before = values[row["name"]]
            changes.append(SettingChange.model_validate({**row, "before": before}))
        values[row["name"]] = row["value"]
    return PlatformSettings(
        values=Settings.model_validate(values), changes=changes[::-1]
    )


@handler_routes.get("/settings", operation_id="get_settings")
def get_settings(db: StatementDb) -> PlatformSettings:
    """Read the platform's settings, with who changed them and when."""
    return load_settings(db)


@handler_routes.put("/settings", operation_id="change_settings")
def change_settings(wanted: Settings, handler: Senior, db: Db) -> PlatformSettings:
    """Change the settings as the signed-in handler, recording each that differs."""
    with db.begin():
        before = current_settings(db).model_dump()
        made = {"handler_id": handler.handler_id, "changed_at": now()}
        changed = [
            {"name": name, "value": value, **made}
            for name, value in wanted.model_dump().items()
            if value != before[name]
        ]
        if changed:
            db.execute(insert(setting_changes), changed)
        return load_settings(db)


@handler_routes.get("/models", operation_id="list_models")
def list_models() -> list[AllowedModel]:
    """List the models the claim agent may use, with their efforts and prices."""
    return allowed_models()
