import asyncio
import base64
import json
import logging
import time
from typing import Any
from urllib.parse import quote, urlencode

# httpx2 is already a dependency (and import) of `mcp`; using it avoids loading
# a second HTTP stack and httpcore's per-request failed `import sniffio`.
import httpx2 as httpx

from keycloak_mcp_server.config import KeycloakConfig

logger = logging.getLogger(__name__)


class KeycloakAPIError(Exception):
    """Keycloak returned an error status; the message includes its response body."""

    def __init__(self, response: httpx.Response) -> None:
        self.status_code = response.status_code
        detail = response.text.strip()[:2000]
        message = f"{response.status_code} {response.reason_phrase} for {response.request.method} {response.request.url}"
        super().__init__(f"{message}: {detail}" if detail else message)


class KeycloakClient:
    def __init__(self, config: KeycloakConfig) -> None:
        self._config = config
        self._http = httpx.AsyncClient(verify=config.verify_ssl, timeout=30.0)
        self._access_token: str | None = None
        self._token_expires_at: float = 0.0
        self._auth_lock = asyncio.Lock()

    async def close(self) -> None:
        await self._http.aclose()

    async def warm_up(self) -> None:
        """Fetch the first token in the background so the first tool call skips it."""
        try:
            await self._ensure_token()
        except Exception:
            logger.debug(
                "Token prefetch failed; will retry on first call", exc_info=True
            )

    def _token_valid(self) -> bool:
        return (
            self._access_token is not None
            and time.monotonic() < self._token_expires_at - 10
        )

    async def _ensure_token(self) -> None:
        if self._token_valid():
            return
        async with self._auth_lock:
            if not self._token_valid():
                await self._authenticate()

    def _invalidate_token(self) -> None:
        self._access_token = None
        self._token_expires_at = 0.0

    async def _authenticate(self) -> None:
        data: dict[str, str]
        if self._config.use_client_credentials:
            data = {
                "grant_type": "client_credentials",
                "client_id": self._config.client_id,
                "client_secret": self._config.client_secret,
            }
        else:
            data = {
                "grant_type": "password",
                "client_id": self._config.client_id,
                "username": self._config.username,
                "password": self._config.password,
            }

        resp = await self._http.post(self._config.token_url, data=data)
        resp.raise_for_status()
        body = resp.json()
        self._access_token = body["access_token"]
        self._token_expires_at = time.monotonic() + body.get("expires_in", 300)

    async def _send(
        self, method: str, url: str, headers: dict[str, str], kwargs: dict[str, Any]
    ) -> httpx.Response:
        await self._ensure_token()
        auth = {"Authorization": f"Bearer {self._access_token}"}
        return await self._http.request(method, url, headers=headers | auth, **kwargs)

    async def request(
        self,
        method: str,
        path: str,
        path_params: dict[str, str] | None = None,
        query_params: dict[str, Any] | None = None,
        body: Any = None,
        raw: bool = False,
        content_type: str | None = None,
    ) -> dict[str, Any] | list[Any] | str:
        """Call the Admin API.

        With `raw=True` a successful 200 body is returned as the response text,
        skipping a JSON decode that the caller would only re-encode.
        """
        # Percent-encode every path parameter so values supplied by an LLM
        # cannot escape their path segment (e.g. "../", "?", "#").
        encoded = {k: quote(str(v), safe="") for k, v in (path_params or {}).items()}
        url = self._config.base_url.rstrip("/") + path.format(**encoded)

        filtered_query: dict[str, Any] = {}
        if query_params:
            filtered_query = {k: v for k, v in query_params.items() if v is not None}

        kwargs: dict[str, Any] = {"params": filtered_query or None}
        headers: dict[str, str] = {}
        if body is not None:
            headers["Content-Type"] = content_type or "application/json"
            if content_type == "multipart/form-data":
                # httpx sets the Content-Type header (with the boundary) itself.
                del headers["Content-Type"]
                fields = dict(body)
                content = fields.pop("file", None)
                if "file_base64" in fields:
                    content = base64.b64decode(fields.pop("file_base64"))
                if content is not None:
                    kwargs["files"] = {"file": ("file", content)}
                kwargs["data"] = {k: str(v) for k, v in fields.items()}
            elif isinstance(body, str):
                kwargs["content"] = body
            elif content_type == "application/x-www-form-urlencoded":
                kwargs["content"] = urlencode(body)
            else:
                kwargs["content"] = json.dumps(body)

        resp = await self._send(method, url, headers, kwargs)
        if resp.status_code == 401:
            # Token revoked or rotated server-side: re-authenticate once.
            self._invalidate_token()
            resp = await self._send(method, url, headers, kwargs)

        if resp.status_code == 204:
            return {"status": "success", "code": 204}
        if resp.status_code == 201:
            location = resp.headers.get("Location", "")
            try:
                result = resp.json()
            except ValueError:
                result = {}
            if location:
                result = result if isinstance(result, dict) else {}
                result["location"] = location
                result["status"] = "created"
            return result or {"status": "created", "code": 201, "location": location}

        if resp.is_error:
            raise KeycloakAPIError(resp)

        if raw and resp.content:
            return resp.text

        try:
            return resp.json()
        except ValueError:
            return resp.text or {"status": "success", "code": resp.status_code}
