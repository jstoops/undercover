"""The app as it is deployed: on Lambda, with the dashboard's build beside it."""

import asyncio
import json
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from mangum import Mangum
from sqlalchemy import event
from sqlalchemy.pool import NullPool, QueuePool

from backend import db
from backend.main import create_app, handler
from backend.tests.stubs import API_KEY

PAGE = "<!doctype html><title>UnderCover Claims</title>"
POSTGRES = "postgresql+psycopg://user:password@database.test:6543/postgres"
BROWSER = {"accept": "text/html,application/xhtml+xml,*/*;q=0.8"}


@pytest.fixture
def built(client, tmp_path):
    """The app with a stand-in build, and a file outside it."""
    folder = tmp_path / "dist"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(PAGE)
    (folder / "assets" / "index.js").write_text("run()")
    (tmp_path / "secret.txt").write_text("the secret")
    return create_app(folder)


@pytest.fixture(autouse=True)
def loop() -> Iterator[None]:
    """Give the handler an event loop, as Lambda's new process does."""
    with asyncio.Runner() as runner:
        asyncio.set_event_loop(runner.get_loop())
        yield
    asyncio.set_event_loop(None)


def ask(lambda_handler, path, **headers):
    """Send the event a Function URL sends for a GET."""
    request = {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": "",
        "headers": {"host": "app.lambda-url.test", **headers},
        "requestContext": {
            "http": {
                "method": "GET",
                "path": path,
                "protocol": "HTTP/1.1",
                "sourceIp": "203.0.113.1",
            },
            "stage": "$default",
        },
        "isBase64Encoded": False,
    }
    answer = lambda_handler(request, None)
    return answer["statusCode"], answer["body"]


def test_lambda_answers_without_the_startup_hook(client):
    status, body = ask(handler, "/api/health")
    assert (status, json.loads(body)) == (200, {"status": "ok"})
    for _ in range(2):
        status, body = ask(handler, "/api/claims/CLM-1001", **{"x-api-key": API_KEY})
        assert (status, json.loads(body)["claim_id"]) == (200, "CLM-1001")


@pytest.mark.parametrize("headers", [{}, BROWSER])
def test_lambda_serves_the_dashboards_pages(built, headers):
    on_lambda = Mangum(built, lifespan="off")
    for path in ("/", "/claims/CLM-1001"):
        assert ask(on_lambda, path, **headers) == (200, PAGE)


def test_a_file_is_served_at_its_path_and_a_page_anywhere_else(built):
    browser = TestClient(built, headers=BROWSER)
    script = browser.get("/assets/index.js")
    assert script.text == "run()"
    assert "javascript" in script.headers["content-type"]
    for path in ("/scoreboard/12", "/docs", "/openapi.json", "/apiary", "/assets"):
        assert browser.get(path).text == PAGE


def test_the_api_answers_as_before_beside_the_dashboard(built):
    browser = TestClient(built, headers=BROWSER)
    for path in ("/api", "/api/", "/api/nothing"):
        unknown = browser.get(path)
        assert (unknown.status_code, unknown.json()) == (404, {"detail": "Not Found"})
    assert browser.delete("/api/health").status_code == 405
    assert browser.post("/claims").status_code == 405


@pytest.mark.parametrize(
    "path",
    [
        "/../secret.txt",
        "/%2e%2e/secret.txt",
        "/..%2fsecret.txt",
        "/..%5csecret.txt",
        "/assets/..%5c..%5csecret.txt",
        "/C:/Windows/win.ini",
        "//127.0.0.1/share/secret.txt",
    ],
)
def test_no_path_leaves_the_build(built, path):
    answer = TestClient(built).get(path)
    assert (answer.status_code, answer.text) == (200, PAGE)


def test_without_a_build_there_is_only_the_api(client, tmp_path):
    api = TestClient(create_app(tmp_path / "dist"))
    assert api.get("/api/health").json() == {"status": "ok"}
    assert api.get("/").json() == {"detail": "Not Found"}
    assert api.get("/openapi.json").status_code == 200


@pytest.fixture
def opened():
    """The arguments of each connection made to a stand-in for Supabase."""
    db.connect.cache_clear()
    made = []

    def note(dialect, record, args, arguments):
        made.append(arguments)
        raise ConnectionRefusedError

    def open_two(database):
        event.listen(database, "do_connect", note)
        for _ in range(2):
            with pytest.raises(ConnectionRefusedError):
                database.connect()
        return made

    yield open_two
    db.connect.cache_clear()


def test_lambda_keeps_no_connection_and_prepares_no_statement(opened, monkeypatch):
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "undercover-app")
    database = db.connect(POSTGRES)
    assert isinstance(database.pool, NullPool)
    for arguments in opened(database):
        assert arguments["prepare_threshold"] is None
        assert "search_path=undercover" in arguments["options"]


def test_elsewhere_the_pool_holds_four(opened, monkeypatch):
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    database = db.connect(POSTGRES)
    assert isinstance(database.pool, QueuePool)
    assert database.pool.size() == db.MAX_CONNECTIONS
    assert all("prepare_threshold" not in arguments for arguments in opened(database))
