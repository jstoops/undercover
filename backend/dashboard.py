"""Serving the dashboard's build, at every path that isn't the API's."""

from http import HTTPStatus
from pathlib import Path

from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Receive, Scope, Send

BUILD = Path("dashboard", "dist")


class Pages(StaticFiles):
    """The build's files, with index.html for any other path, which is a page's."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        """Return the file at the path, or index.html."""
        try:
            return await super().get_response(path, scope)
        except HTTPException as missing:
            if missing.status_code != HTTPStatus.NOT_FOUND:
                raise
            return await super().get_response("index.html", scope)


def serve(app: FastAPI, folder: Path) -> None:
    """Serve the build where no route matches, so the API answers as it always does."""
    pages, not_found = Pages(directory=folder), app.router.default

    async def answer(scope: Scope, receive: Receive, send: Send) -> None:
        api = scope["type"] != "http" or f"{scope['path']}/".startswith("/api/")
        await (not_found if api else pages)(scope, receive, send)

    app.router.default = answer
