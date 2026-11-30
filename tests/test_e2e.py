import json
import os
import shutil
import time

import httpx2 as httpx
import pytest
from mcp import Client
from mcp.types import TextContent
from testcontainers.core.container import DockerContainer

from keycloak_mcp_server.config import KeycloakConfig
from keycloak_mcp_server.server import create_server

# On CI a missing Docker must fail the job instead of silently skipping it.
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        shutil.which("docker") is None and not os.environ.get("CI"),
        reason="Docker not available",
    ),
]


def _wait_until_ready(url: str, timeout: float = 180) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{url}/realms/master", timeout=5).status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(2)
    raise TimeoutError("Keycloak did not become ready in time")


@pytest.fixture(scope="module")
def keycloak_url():
    container = DockerContainer("quay.io/keycloak/keycloak:26.5.3")
    container.with_command("start-dev")
    container.with_env("KC_BOOTSTRAP_ADMIN_USERNAME", "admin")
    container.with_env("KC_BOOTSTRAP_ADMIN_PASSWORD", "admin")
    container.with_exposed_ports(8080)

    with container as kc:
        url = f"http://{kc.get_container_host_ip()}:{kc.get_exposed_port(8080)}"
        _wait_until_ready(url)
        yield url


def _server(url: str, **config):
    server, _ = create_server(KeycloakConfig(base_url=url, **config))
    return server


def _admin_server(url: str):
    return _server(url, username="admin", password="admin")


async def _call(client: Client, name: str, args: dict):
    res = await client.call_tool(name, args)
    content = res.content[0]
    assert isinstance(content, TextContent)
    assert res.is_error is False, content.text
    return json.loads(content.text)


async def _call_error(client: Client, name: str, args: dict) -> dict:
    res = await client.call_tool(name, args)
    content = res.content[0]
    assert isinstance(content, TextContent)
    assert res.is_error is True, content.text
    return json.loads(content.text)


async def test_create_search_and_delete_user_against_real_keycloak(keycloak_url):
    async with Client(_admin_server(keycloak_url)) as client:
        realms = await _call(client, "list_realms", {})
        assert "master" in [r["realm"] for r in realms]

        await _call(
            client,
            "create_user",
            {
                "realm": "master",
                "user_data": {"username": "mcp-e2e", "enabled": True},
            },
        )
        users = await _call(
            client, "list_users", {"realm": "master", "search": "mcp-e2e"}
        )
        assert [u["username"] for u in users] == ["mcp-e2e"]

        await _call(
            client, "delete_user", {"realm": "master", "user_id": users[0]["id"]}
        )
        users = await _call(
            client, "list_users", {"realm": "master", "search": "mcp-e2e"}
        )
        assert users == []


async def test_unknown_realm_returns_404_tool_error(keycloak_url):
    async with Client(_admin_server(keycloak_url)) as client:
        error = await _call_error(client, "get_realm", {"realm": "no-such-realm"})
    assert error["type"] == "KeycloakAPIError"
    assert "404" in error["error"]


async def test_path_traversal_in_arguments_cannot_escape_the_segment(keycloak_url):
    async with Client(_admin_server(keycloak_url)) as client:
        error = await _call_error(
            client, "get_user", {"realm": "master", "user_id": "../../master"}
        )
    assert error["type"] == "KeycloakAPIError"
    assert "404" in error["error"] or "400" in error["error"]


async def test_wrong_password_is_rejected(keycloak_url):
    server = _server(keycloak_url, username="admin", password="wrong")
    async with Client(server) as client:
        error = await _call_error(client, "list_realms", {})
    assert error["type"] == "HTTPStatusError"


async def test_client_credentials_flow_is_authenticated_but_least_privilege(
    keycloak_url,
):
    async with Client(_admin_server(keycloak_url)) as admin:
        await _call(
            admin,
            "create_client",
            {
                "realm": "master",
                "client_data": {
                    "clientId": "mcp-e2e-svc",
                    "publicClient": False,
                    "serviceAccountsEnabled": True,
                    "secret": "e2e-secret",
                },
            },
        )

    server = _server(keycloak_url, client_id="mcp-e2e-svc", client_secret="e2e-secret")
    async with Client(server) as client:
        # The token is issued (not 401), but the service account has no roles.
        error = await _call_error(client, "list_realms", {})
    assert error["type"] == "KeycloakAPIError"
    assert "403" in error["error"]
