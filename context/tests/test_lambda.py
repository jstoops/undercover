"""The context layer on Lambda, and as it is served on the laptop."""

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from context.server import build_server, handler

ACCEPT = "application/json, text/event-stream"


@pytest.fixture(autouse=True)
def loop() -> Iterator[None]:
    """Give the handler an event loop, as Lambda's new process does."""
    with asyncio.Runner() as runner:
        asyncio.set_event_loop(runner.get_loop())
        yield
    asyncio.set_event_loop(None)


def message(method, **params):
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}


def ask(method, **params):
    """Send the event a Function URL sends for one message."""
    event = {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": "/mcp",
        "rawQueryString": "",
        "headers": {
            "host": "abc123.lambda-url.us-east-1.on.aws",
            "content-type": "application/json",
            "accept": ACCEPT,
        },
        "requestContext": {
            "http": {
                "method": "POST",
                "path": "/mcp",
                "protocol": "HTTP/1.1",
                "sourceIp": "203.0.113.1",
            },
            "stage": "$default",
        },
        "body": json.dumps(message(method, **params)),
        "isBase64Encoded": False,
    }
    answer = handler(event, None)
    assert answer["statusCode"] == 200, answer
    return json.loads(answer["body"])["result"]


def test_two_requests_in_one_process_read_no_file(monkeypatch):
    def read_text(*args, **kwargs):
        raise AssertionError("The files are read once, as the process starts")

    monkeypatch.setattr(Path, "read_text", read_text)
    assert len(ask("tools/list")["tools"]) == 7
    asked = {"name": "lookup_term", "arguments": {"term": "carrier"}}
    [block] = ask("tools/call", **asked)["content"]
    assert json.loads(block["text"])["term"] == "Carrier"


@pytest.mark.parametrize(
    ("host", "status"), [("127.0.0.1:8006", 200), ("elsewhere.test", 421)]
)
def test_on_the_laptop_it_answers_only_this_computer(host, status):
    with TestClient(build_server(None).streamable_http_app()) as client:
        headers = {"accept": ACCEPT, "host": host}
        answer = client.post("/mcp", json=message("tools/list"), headers=headers)
    assert answer.status_code == status
