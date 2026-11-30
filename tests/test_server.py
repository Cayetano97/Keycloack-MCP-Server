import json

import httpx2 as httpx
from conftest import FakeKeycloak, body_of, make_client
from mcp import Client
from mcp.types import CallToolResult, TextContent

from keycloak_mcp_server.config import KeycloakConfig
from keycloak_mcp_server.server import ALL_ENDPOINTS, create_server


def _server_with(handler) -> tuple:
    server, kc = create_server(KeycloakConfig(base_url="http://kc.test"))
    fake: FakeKeycloak = make_client(handler)
    kc._http = fake.client._http
    return server, fake.seen


def _text(res: CallToolResult) -> str:
    content = res.content[0]
    assert isinstance(content, TextContent)
    return content.text


async def test_list_tools_exposes_every_endpoint():
    server, _ = _server_with(None)
    names: set[str] = set()
    async with Client(server) as client:
        cursor = None
        while True:
            page = await client.list_tools(cursor=cursor)
            names |= {t.name for t in page.tools}
            cursor = page.next_cursor
            if not cursor:
                break
    assert names == {e.name for e in ALL_ENDPOINTS}


async def test_call_tool_sends_request_and_returns_json_body():
    server, seen = _server_with(
        lambda r: httpx.Response(200, json=[{"realm": "master"}])
    )
    async with Client(server) as client:
        res = await client.call_tool("list_realms", {})
    assert res.is_error is False
    assert json.loads(_text(res)) == [{"realm": "master"}]
    assert seen[0].method == "GET"
    assert seen[0].url.path == "/admin/realms"


async def test_arguments_are_routed_to_path_query_and_body():
    server, seen = _server_with(lambda r: httpx.Response(204))
    async with Client(server) as client:
        await client.call_tool(
            "list_users", {"realm": "my realm", "search": "bob", "max": 5}
        )
        await client.call_tool(
            "create_user",
            {"realm": "r", "user_data": {"username": "bob", "enabled": True}},
        )
    listing, creation = seen
    assert listing.method == "GET"
    assert listing.url.raw_path.startswith(b"/admin/realms/my%20realm/users?")
    assert dict(listing.url.params) == {"search": "bob", "max": "5"}
    assert creation.method == "POST"
    assert creation.url.path == "/admin/realms/r/users"
    assert body_of(creation) == {"username": "bob", "enabled": True}


async def test_form_endpoints_are_sent_urlencoded():
    server, seen = _server_with(lambda r: httpx.Response(204))
    async with Client(server) as client:
        await client.call_tool(
            "invite_user_to_organization",
            {"realm": "r", "org_id": "o1", "invitation_data": {"email": "a@b.c"}},
        )
    req = seen[0]
    assert req.method == "POST"
    assert req.url.path == "/admin/realms/r/organizations/o1/members/invite-user"
    assert req.headers["content-type"] == "application/x-www-form-urlencoded"
    assert req.content == b"email=a%40b.c"


async def test_json_results_are_compact_and_keep_unicode():
    server, _ = _server_with(lambda r: httpx.Response(200, json={"name": "Ñandú"}))
    async with Client(server) as client:
        res = await client.call_tool("list_realms", {})
    assert _text(res) == '{"name":"Ñandú"}'


async def test_non_json_results_pass_through_unchanged():
    server, _ = _server_with(lambda r: httpx.Response(200, text="<xml/>"))
    async with Client(server) as client:
        res = await client.call_tool("list_realms", {})
    assert res.is_error is False
    assert _text(res) == "<xml/>"


async def test_unknown_tool_is_error():
    server, seen = _server_with(None)
    async with Client(server) as client:
        res = await client.call_tool("does_not_exist", {})
    assert res.is_error is True
    assert "Unknown tool" in _text(res)
    assert seen == []


async def test_missing_required_argument_is_error_without_calling_keycloak():
    server, seen = _server_with(None)
    async with Client(server) as client:
        res = await client.call_tool("get_user", {"realm": "r"})
    assert res.is_error is True
    assert seen == []


async def test_api_error_becomes_error_tool_result():
    server, _ = _server_with(
        lambda r: httpx.Response(404, json={"error": "Realm not found."})
    )
    async with Client(server) as client:
        res = await client.call_tool("list_realms", {})
    assert res.is_error is True
    payload = json.loads(_text(res))
    assert payload["type"] == "KeycloakAPIError"
    assert "Realm not found." in payload["error"]
