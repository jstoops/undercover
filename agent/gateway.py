"""The Gateway's route: its tools' names, the signature it needs and its refusals."""

import json
import re
from collections.abc import Generator
from functools import cache
from threading import Lock
from typing import Any

import boto3
import botocore.session
import httpx
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.exceptions import NoCredentialsError
from mcp.shared.exceptions import McpError

from agent import api, mcp_calls

SERVICE = "bedrock-agentcore"
APP, CONTEXT = "undercover-app", "undercover-context"
# How the Gateway words an answer from the app that isn't a success.
APP_ERROR = re.compile(r"API request failed with status: (\d+) - (.*)", re.DOTALL)
# How the Gateway words a 429 from Lambda: from the app, then from the context layer as
# it opens a session and as it calls the tool.
BUSY = re.compile(
    r"API request failed with status: 429|returned HTTP 429|statusCode=429"
)
POLICY_REFUSAL = "Tool Execution Denied"
# On Runtime the credentials may come from a service that boto3 asks only once.
CREDENTIAL_TRIES = 3
looking_up = Lock()


class Signature(httpx.Auth):
    """Signs each request with the credentials and region the AWS CLI uses."""

    requires_request_body = True

    def __init__(self) -> None:
        settings = botocore.session.Session()
        settings.set_config_variable("metadata_service_num_attempts", CREDENTIAL_TRIES)
        session = boto3.Session(botocore_session=settings)
        credentials = session.get_credentials()
        if credentials is None:
            raise NoCredentialsError
        self.credentials = credentials
        self.region = session.region_name

    def auth_flow(
        self, request: httpx.Request
    ) -> Generator[httpx.Request, httpx.Response, None]:
        """Add the signature's headers to a request."""
        signed = AWSRequest(
            method=request.method,
            url=str(request.url),
            data=request.content,
            headers={
                "Host": request.url.netloc.decode(),
                "Content-Type": request.headers["Content-Type"],
            },
        )
        # Read for each request, so credentials that expire are renewed.
        credentials = self.credentials.get_frozen_credentials()
        SigV4Auth(credentials, SERVICE, self.region).add_auth(signed)
        request.headers.update(dict(signed.headers.items()))
        yield request


@cache
def make_signature() -> Signature:
    """Make the one signature, or raise when there are no credentials, to ask again."""
    return Signature()


def shared_signature() -> Signature:
    """Return the signature that every claim agent shares.

    Claim agents that start together would otherwise each look up the credentials at
    once. The lock has the first look them up, while the others wait for its answer.
    """
    with looking_up:
        return make_signature()


class Gateway:
    """Calls each layer's tools through the Gateway, whose Policy may refuse one."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.signature = shared_signature()

    @api.ask_again.wraps
    def call(self, name: str, arguments: api.Json) -> mcp_calls.Answer:
        """Call a tool, or raise the refusal when the Policy forbids it.

        A call that Lambda has no room for is made again, as in agent/api.py.
        """
        try:
            answer = mcp_calls.call_tool(self.url, name, arguments, self.signature)
        except McpError as error:
            if error.error.message.startswith(POLICY_REFUSAL):
                raise api.GatewayRefused(error.error.message) from error
            raise
        if answer.failed and BUSY.search(answer.text):
            raise api.Busy(f"AWS had no room for {name}")
        return answer

    def call_app(self, operation: str, arguments: api.Json) -> Any:
        """Call one of the app's operations and return its answer."""
        answer = self.call(self.app_name(operation), arguments)
        if not answer.failed:
            return json.loads(answer.text)
        said = APP_ERROR.search(answer.text)
        if said and api.is_refusal(int(said[1])):
            raise api.Refused(api.refusal_text(json.loads(said[2])))
        raise RuntimeError(f"The Gateway couldn't call {operation}: {answer.text}")

    def call_context(self, tool: str, arguments: api.Json) -> api.Json:
        """Call one of the context layer's tools and return its answer."""
        answer = self.call(self.context_name(tool), arguments)
        return mcp_calls.context_answer(answer, tool)

    def app_name(self, operation: str) -> str:
        """Return an operation's name, which starts with its target's."""
        return f"{APP}___{operation}"

    def context_name(self, tool: str) -> str:
        """Return a context layer tool's name, which starts with its target's."""
        return f"{CONTEXT}___{tool}"
