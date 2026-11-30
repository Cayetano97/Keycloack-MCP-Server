import asyncio

import httpx2 as httpx
import pytest
from conftest import body_of, form_of, make_client

from keycloak_mcp_server.client import KeycloakAPIError
from keycloak_mcp_server.config import KeycloakConfig


def _config(**kw) -> KeycloakConfig:
    kw.setdefault("base_url", "http://kc.test")
    return KeycloakConfig(**kw)


async def test_path_params_are_percent_encoded():
    fake = make_client()
    await fake.client.request(
        "GET",
        "/admin/realms/{realm}/users/{id}",
        {"realm": "my realm", "id": "../../other?x=1#"},
    )
    assert fake.seen[0].url.raw_path == (
        b"/admin/realms/my%20realm/users/..%2F..%2Fother%3Fx%3D1%23"
    )
    await fake.client.close()


async def test_trailing_slash_in_base_url_is_ignored():
    fake = make_client(config=_config(base_url="http://kc.test/"))
    await fake.client.request("GET", "/admin/realms")
    assert fake.seen[0].url.path == "/admin/realms"
    await fake.client.close()


async def test_none_query_params_dropped_and_body_sent():
    fake = make_client()
    await fake.client.request(
        "POST", "/x", query_params={"a": 1, "b": None}, body={"k": "v"}
    )
    req = fake.seen[0]
    assert dict(req.url.params) == {"a": "1"}
    assert body_of(req) == {"k": "v"}
    assert req.headers["content-type"] == "application/json"
    await fake.client.close()


async def test_string_body_is_sent_verbatim():
    fake = make_client()
    await fake.client.request("PUT", "/x", body="raw text")
    assert fake.seen[0].content == b"raw text"
    await fake.client.close()


async def test_request_without_body_has_no_content_type():
    fake = make_client()
    await fake.client.request("GET", "/x")
    assert "content-type" not in fake.seen[0].headers
    await fake.client.close()


async def test_password_grant_token_request():
    fake = make_client(config=_config(username="alice", password="pw"))
    await fake.client.request("GET", "/x")
    assert form_of(fake.token_requests[0]) == {
        "grant_type": "password",
        "client_id": "admin-cli",
        "username": "alice",
        "password": "pw",
    }
    await fake.client.close()


async def test_client_credentials_grant_token_request():
    fake = make_client(
        config=_config(client_id="svc", client_secret="shh", username="ignored")
    )
    await fake.client.request("GET", "/x")
    assert form_of(fake.token_requests[0]) == {
        "grant_type": "client_credentials",
        "client_id": "svc",
        "client_secret": "shh",
    }
    await fake.client.close()


async def test_token_is_requested_from_the_admin_realm():
    fake = make_client(config=_config(admin_realm="ops", username="a", password="b"))
    await fake.client.request("GET", "/x")
    assert fake.token_requests[0].url.path == (
        "/realms/ops/protocol/openid-connect/token"
    )
    await fake.client.close()


async def test_bearer_token_is_sent():
    fake = make_client()
    await fake.client.request("GET", "/x")
    assert fake.seen[0].headers["authorization"] == "Bearer tok0"
    await fake.client.close()


async def test_token_is_reused_between_requests():
    fake = make_client()
    for _ in range(3):
        await fake.client.request("GET", "/x")
    assert len(fake.token_requests) == 1
    assert {r.headers["authorization"] for r in fake.seen} == {"Bearer tok0"}
    await fake.client.close()


async def test_concurrent_requests_authenticate_once():
    fake = make_client()
    await asyncio.gather(*(fake.client.request("GET", "/x") for _ in range(10)))
    assert len(fake.token_requests) == 1
    assert len(fake.seen) == 10
    await fake.client.close()


async def test_expired_token_is_refreshed():
    fake = make_client()
    await fake.client.request("GET", "/x")
    fake.client._token_expires_at = 0.0
    await fake.client.request("GET", "/x")
    assert len(fake.token_requests) == 2
    assert fake.seen[1].headers["authorization"] == "Bearer tok1"
    await fake.client.close()


async def test_token_close_to_expiry_is_refreshed_early():
    fake = make_client()
    fake.token_response = httpx.Response(
        200, json={"access_token": "short", "expires_in": 5}
    )
    await fake.client.request("GET", "/x")
    await fake.client.request("GET", "/x")
    assert len(fake.token_requests) == 2
    await fake.client.close()


async def test_401_triggers_single_reauthentication():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return (
            httpx.Response(401) if calls == 1 else httpx.Response(200, json={"ok": 1})
        )

    fake = make_client(handler)
    assert await fake.client.request("GET", "/x") == {"ok": 1}
    assert len(fake.seen) == 2
    assert len(fake.token_requests) == 2
    assert fake.seen[0].headers["authorization"] == "Bearer tok0"
    assert fake.seen[1].headers["authorization"] == "Bearer tok1"
    await fake.client.close()


async def test_persistent_401_raises_after_one_retry():
    fake = make_client(lambda r: httpx.Response(401, json={"error": "nope"}))
    with pytest.raises(KeycloakAPIError) as exc:
        await fake.client.request("GET", "/x")
    assert exc.value.status_code == 401
    assert len(fake.seen) == 2
    await fake.client.close()


async def test_token_endpoint_error_raises_http_status_error():
    fake = make_client()
    fake.token_response = httpx.Response(401, json={"error": "bad"})
    with pytest.raises(httpx.HTTPStatusError):
        await fake.client.request("GET", "/x")
    assert fake.seen == []
    await fake.client.close()


async def test_warm_up_prefetches_token():
    fake = make_client()
    await fake.client.warm_up()
    await fake.client.request("GET", "/x")
    assert len(fake.token_requests) == 1
    await fake.client.close()


async def test_warm_up_failure_is_swallowed_and_retried_on_first_call():
    fake = make_client()
    fake.token_response = httpx.Response(500)
    await fake.client.warm_up()  # must not raise
    assert fake.client._access_token is None

    fake.token_response = None
    await fake.client.request("GET", "/x")
    assert len(fake.token_requests) == 2
    assert len(fake.seen) == 1
    await fake.client.close()


async def test_error_message_includes_status_and_response_body():
    fake = make_client(
        lambda r: httpx.Response(
            409, json={"errorMessage": "User exists with same username"}
        )
    )
    with pytest.raises(KeycloakAPIError, match="User exists with same username") as e:
        await fake.client.request("POST", "/x", body={})
    assert e.value.status_code == 409
    assert "409" in str(e.value)
    await fake.client.close()


async def test_error_body_is_truncated():
    fake = make_client(lambda r: httpx.Response(500, text="x" * 10_000))
    with pytest.raises(KeycloakAPIError) as e:
        await fake.client.request("GET", "/x")
    assert len(str(e.value)) < 2_500
    await fake.client.close()


async def test_204_returns_success_marker():
    fake = make_client(lambda r: httpx.Response(204))
    result = await fake.client.request("DELETE", "/x")
    assert result == {"status": "success", "code": 204}
    await fake.client.close()


async def test_201_returns_created_with_location():
    fake = make_client(
        lambda r: httpx.Response(201, headers={"Location": "http://kc.test/x/42"})
    )
    created = await fake.client.request("POST", "/x", body={})
    assert created == {"status": "created", "location": "http://kc.test/x/42"}
    await fake.client.close()


async def test_201_json_body_is_kept_and_location_added():
    fake = make_client(
        lambda r: httpx.Response(
            201, json={"id": "7"}, headers={"Location": "http://kc.test/x/7"}
        )
    )
    created = await fake.client.request("POST", "/x", body={})
    assert created == {
        "id": "7",
        "status": "created",
        "location": "http://kc.test/x/7",
    }
    await fake.client.close()


async def test_201_without_location_or_body_returns_created_marker():
    fake = make_client(lambda r: httpx.Response(201))
    created = await fake.client.request("POST", "/x", body={})
    assert created == {"status": "created", "code": 201, "location": ""}
    await fake.client.close()


async def test_non_json_success_returns_text():
    fake = make_client(lambda r: httpx.Response(200, text="plain"))
    assert await fake.client.request("GET", "/x") == "plain"
    await fake.client.close()


async def test_empty_200_returns_success_marker():
    fake = make_client(lambda r: httpx.Response(200))
    result = await fake.client.request("GET", "/x")
    assert result == {"status": "success", "code": 200}
    await fake.client.close()


async def test_raw_returns_body_text_without_decoding():
    fake = make_client(lambda r: httpx.Response(200, text='{"a": 1}'))
    assert await fake.client.request("GET", "/x", raw=True) == '{"a": 1}'
    assert await fake.client.request("GET", "/x") == {"a": 1}
    await fake.client.close()


async def test_form_content_type_sends_urlencoded_body():
    fake = make_client(lambda r: httpx.Response(204))
    await fake.client.request(
        "POST",
        "/x",
        body={"email": "a@b.c", "firstName": "A B"},
        content_type="application/x-www-form-urlencoded",
    )
    req = fake.seen[0]
    assert req.headers["content-type"] == "application/x-www-form-urlencoded"
    assert form_of(req) == {"email": "a@b.c", "firstName": "A B"}


async def test_multipart_upload_sends_file_part_and_form_fields():
    fake = make_client(lambda r: httpx.Response(204))
    await fake.client.request(
        "POST",
        "/x",
        body={"file": "PEM-DATA", "keystoreFormat": "Certificate PEM"},
        content_type="multipart/form-data",
    )
    req = fake.seen[0]
    assert req.headers["content-type"].startswith("multipart/form-data; boundary=")
    assert b'name="file"' in req.content
    assert b"PEM-DATA" in req.content
    assert b"Certificate PEM" in req.content


async def test_multipart_upload_accepts_base64_binary_file():
    fake = make_client(lambda r: httpx.Response(204))
    await fake.client.request(
        "POST",
        "/x",
        body={"file_base64": "AAEC"},
        content_type="multipart/form-data",
    )
    assert b"\x00\x01\x02" in fake.seen[0].content


async def test_text_plain_string_body_is_sent_with_that_content_type():
    fake = make_client(lambda r: httpx.Response(204))
    await fake.client.request("PUT", "/x", body="label", content_type="text/plain")
    req = fake.seen[0]
    assert req.headers["content-type"] == "text/plain"
    assert req.content == b"label"
