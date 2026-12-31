"""The Gateway's route: its tools' names, the signature it needs and its refusals."""

import json
import re
from collections.abc import Generator
from typing import Any

import boto3
import httpx
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.exceptions import NoCredentialsError
from mcp.shared.exceptions import McpError

from agent import api, mcp_calls

SERVICE = "bedrock-agentcore"
APP = "undercover-app"
# How the Gateway words an answer from the app that isn't a success.
APP_ERROR = re.compile(r"API request failed with status: (\d+) - (.*)", re.DOTALL)
POLICY_REFUSAL = "Tool Execution Denied"


class Signature(httpx.Auth):
    """Signs each request with the credentials and region the AWS CLI uses."""

    requires_request_body = True

    def __init__(self) -> None:
        session = boto3.Session()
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


class Gateway:
    """Calls each layer's tools through the Gateway, whose Policy may refuse one."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.signature = Signature()

    def call(self, name: str, arguments: api.Json) -> mcp_calls.Answer:
        """Call a tool, or raise the refusal when the Policy forbids it."""
        try:
            return mcp_calls.call_tool(self.url, name, arguments, self.signature)
        except McpError as error:
            if error.error.message.startswith(POLICY_REFUSAL):
                raise api.GatewayRefused(error.error.message) from error
            raise

    def call_app(self, operation: str, arguments: api.Json) -> Any:
        """Call one of the app's operations and return its answer."""
        answer = self.call(self.app_name(operation), arguments)
        if not answer.failed:
            return json.loads(answer.text)
        said = APP_ERROR.search(answer.text)
        if said and api.is_refusal(int(said[1])):
            raise api.Refused(api.refusal_text(json.loads(said[2])))
        raise RuntimeError(f"The Gateway couldn't call {operation}: {answer.text}")

    def app_name(self, operation: str) -> str:
        """Return an operation's name, which starts with its target's."""
        return f"{APP}___{operation}"
