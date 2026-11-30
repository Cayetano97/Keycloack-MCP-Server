import argparse
import asyncio
import json
import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
)

from keycloak_mcp_server.client import KeycloakClient
from keycloak_mcp_server.config import KeycloakConfig
from keycloak_mcp_server.endpoints import EndpointDef
from keycloak_mcp_server.endpoints.attack_detection import ENDPOINTS as ATTACK_DETECTION
from keycloak_mcp_server.endpoints.authentication import ENDPOINTS as AUTHENTICATION
from keycloak_mcp_server.endpoints.authorization_services import (
    ENDPOINTS as AUTHORIZATION_SERVICES,
)
from keycloak_mcp_server.endpoints.certificates import ENDPOINTS as CERTIFICATES
from keycloak_mcp_server.endpoints.client_initial_access import (
    ENDPOINTS as CLIENT_INITIAL_ACCESS,
)
from keycloak_mcp_server.endpoints.client_registration_policy import (
    ENDPOINTS as CLIENT_REG_POLICY,
)
from keycloak_mcp_server.endpoints.client_role_mappings import (
    ENDPOINTS as CLIENT_ROLE_MAPPINGS,
)
from keycloak_mcp_server.endpoints.client_scopes import ENDPOINTS as CLIENT_SCOPES
from keycloak_mcp_server.endpoints.clients import ENDPOINTS as CLIENTS
from keycloak_mcp_server.endpoints.component import ENDPOINTS as COMPONENT
from keycloak_mcp_server.endpoints.groups import ENDPOINTS as GROUPS
from keycloak_mcp_server.endpoints.identity_providers import (
    ENDPOINTS as IDENTITY_PROVIDERS,
)
from keycloak_mcp_server.endpoints.key import ENDPOINTS as KEY
from keycloak_mcp_server.endpoints.organizations import ENDPOINTS as ORGANIZATIONS
from keycloak_mcp_server.endpoints.protocol_mappers import ENDPOINTS as PROTOCOL_MAPPERS
from keycloak_mcp_server.endpoints.realms import ENDPOINTS as REALMS
from keycloak_mcp_server.endpoints.roles import ENDPOINTS as ROLES
from keycloak_mcp_server.endpoints.roles_by_id import ENDPOINTS as ROLES_BY_ID
from keycloak_mcp_server.endpoints.scope_mappings import ENDPOINTS as SCOPE_MAPPINGS
from keycloak_mcp_server.endpoints.users import ENDPOINTS as USERS
from keycloak_mcp_server.endpoints.workflows import ENDPOINTS as WORKFLOWS

logger = logging.getLogger(__name__)

ALL_ENDPOINTS: list[EndpointDef] = [
    *ATTACK_DETECTION,
    *AUTHENTICATION,
    *AUTHORIZATION_SERVICES,
    *CERTIFICATES,
    *CLIENT_INITIAL_ACCESS,
    *CLIENT_REG_POLICY,
    *CLIENT_ROLE_MAPPINGS,
    *CLIENT_SCOPES,
    *CLIENTS,
    *COMPONENT,
    *GROUPS,
    *IDENTITY_PROVIDERS,
    *KEY,
    *ORGANIZATIONS,
    *PROTOCOL_MAPPERS,
    *REALMS,
    *ROLES,
    *ROLES_BY_ID,
    *SCOPE_MAPPINGS,
    *USERS,
    *WORKFLOWS,
]

ENDPOINTS_BY_NAME: dict[str, EndpointDef] = {ep.name: ep for ep in ALL_ENDPOINTS}

TOOLS: list[Tool] = [
    Tool(name=ep.name, description=ep.description, input_schema=ep.input_schema())
    for ep in ALL_ENDPOINTS
]


def _text_result(text: str, *, is_error: bool = False) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=text)], is_error=is_error
    )


def create_server(
    config: KeycloakConfig | None = None,
) -> tuple[Server, KeycloakClient]:
    client = KeycloakClient(config or KeycloakConfig())

    @asynccontextmanager
    async def lifespan(_server: Server) -> AsyncIterator[None]:
        warm_up = asyncio.create_task(client.warm_up())
        try:
            yield
        finally:
            warm_up.cancel()
            await client.close()

    async def list_tools(
        ctx: ServerRequestContext, params: PaginatedRequestParams | None
    ) -> ListToolsResult:
        return ListToolsResult(tools=TOOLS)

    async def call_tool(
        ctx: ServerRequestContext, params: CallToolRequestParams
    ) -> CallToolResult:
        ep = ENDPOINTS_BY_NAME.get(params.name)
        if not ep:
            return _text_result(
                json.dumps({"error": f"Unknown tool: {params.name}"}), is_error=True
            )

        try:
            path_params, query_params, body = ep.extract_args(params.arguments or {})
            result = await client.request(
                method=ep.method,
                path=ep.path,
                path_params=path_params,
                query_params=query_params,
                body=body,
                raw=True,
                content_type=ep.content_type,
            )
            # Compact JSON: the pure-Python indent encoder is ~10x slower and the
            # whitespace only costs the model tokens.
            text = (
                json.dumps(
                    result, ensure_ascii=False, separators=(",", ":"), default=str
                )
                if not isinstance(result, str)
                else result
            )
            return _text_result(text)
        except Exception as e:
            logger.exception("Error calling tool %s", params.name)
            return _text_result(
                json.dumps({"error": str(e), "type": type(e).__name__}), is_error=True
            )

    server = Server(
        "keycloak-admin",
        lifespan=lifespan,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )
    return server, client


def _run_http(server: Server, host: str, port: int) -> None:
    import uvicorn

    app = server.streamable_http_app(host=host)
    uvicorn.run(app, host=host, port=port)


async def _run_stdio(server: Server) -> None:
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream, write_stream, server.create_initialization_options()
        )


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[logging.StreamHandler(sys.stderr)],
    )

    # One INFO line per HTTP request to stderr is pure overhead on the hot path.
    logging.getLogger("httpx2").setLevel(logging.WARNING)

    from dotenv import load_dotenv

    load_dotenv()

    parser = argparse.ArgumentParser(description="Keycloak MCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
        help="Transport type (default: stdio)",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host for HTTP transport (default: 127.0.0.1; the server has no "
        "authentication, only bind to other interfaces behind a trusted proxy)",
    )
    parser.add_argument(
        "--port", type=int, default=8080, help="Port for HTTP transport"
    )
    args = parser.parse_args()

    server, _ = create_server()

    if args.transport == "streamable-http":
        _run_http(server, args.host, args.port)
    else:
        asyncio.run(_run_stdio(server))


if __name__ == "__main__":
    main()
