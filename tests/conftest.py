import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx2 as httpx

from keycloak_mcp_server.client import KeycloakClient
from keycloak_mcp_server.config import KeycloakConfig

Handler = Callable[[httpx.Request], httpx.Response]


@dataclass
class FakeKeycloak:
    client: KeycloakClient
    seen: list[httpx.Request] = field(default_factory=list)
    token_requests: list[httpx.Request] = field(default_factory=list)
    # Set to force a specific answer from the token endpoint.
    token_response: httpx.Response | None = None


def make_client(
    handler: Handler | None = None,
    config: KeycloakConfig | None = None,
) -> FakeKeycloak:
    """KeycloakClient backed by an in-memory fake Keycloak.

    Token requests are answered automatically with a distinct token each time
    (`tok0`, `tok1`, ...) and recorded in `token_requests`; every other request goes
    to `handler` (default: 200 with an empty JSON list) and is recorded in `seen`.
    """
    fake = FakeKeycloak(
        KeycloakClient(
            config
            or KeycloakConfig(base_url="http://kc.test", username="a", password="b")
        )
    )

    async def dispatch(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/protocol/openid-connect/token"):
            fake.token_requests.append(request)
            # Yield so concurrent callers actually overlap with the token fetch.
            await asyncio.sleep(0.01)
            return fake.token_response or httpx.Response(
                200,
                json={
                    "access_token": f"tok{len(fake.token_requests) - 1}",
                    "expires_in": 300,
                },
            )
        fake.seen.append(request)
        return handler(request) if handler else httpx.Response(200, json=[])

    fake.client._http = httpx.AsyncClient(transport=httpx.MockTransport(dispatch))
    return fake


def body_of(request: httpx.Request):
    return json.loads(request.content)


def form_of(request: httpx.Request) -> dict[str, str]:
    return dict(httpx.QueryParams(request.content.decode()))
