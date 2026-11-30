import re
from collections import Counter
from pathlib import Path

from keycloak_mcp_server.endpoints import REALM, EndpointDef, Param
from keycloak_mcp_server.server import ALL_ENDPOINTS, TOOLS


def _all_params(ep: EndpointDef) -> list[Param]:
    return [
        *ep.path_params,
        *ep.query_params,
        *([ep.body_param] if ep.body_param else []),
    ]


def test_tool_names_unique():
    dupes = [n for n, c in Counter(e.name for e in ALL_ENDPOINTS).items() if c > 1]
    assert dupes == []


def test_method_and_path_pairs_unique():
    pairs = Counter((e.method, e.path) for e in ALL_ENDPOINTS)
    assert [p for p, c in pairs.items() if c > 1] == []


def test_tool_names_are_snake_case_and_described():
    for ep in ALL_ENDPOINTS:
        assert re.fullmatch(r"[a-z][a-z0-9_]*", ep.name), ep.name
        assert ep.description.strip(), ep.name


def test_path_placeholders_match_declared_params():
    for ep in ALL_ENDPOINTS:
        placeholders = set(re.findall(r"\{(\w+)\}", ep.path))
        assert placeholders == {p.name for p in ep.path_params}, ep.name


def test_all_paths_stay_under_the_admin_api():
    for ep in ALL_ENDPOINTS:
        assert ep.path.startswith("/admin/realms"), ep.name


def test_endpoints_only_use_get_post_put_delete():
    assert {e.method for e in ALL_ENDPOINTS} <= {"GET", "POST", "PUT", "DELETE"}


def test_get_endpoints_have_no_body():
    assert [e.name for e in ALL_ENDPOINTS if e.method == "GET" and e.body_param] == []


def test_param_names_do_not_collide_within_an_endpoint():
    for ep in ALL_ENDPOINTS:
        names = [p.name for p in _all_params(ep)]
        assert len(names) == len(set(names)), ep.name


def test_path_params_are_required_strings():
    for ep in ALL_ENDPOINTS:
        for p in ep.path_params:
            assert p.required, (ep.name, p.name)
            assert p.param_type == "string", (ep.name, p.name)


def test_param_types_are_json_schema_types():
    allowed = {"string", "integer", "boolean"}
    for ep in ALL_ENDPOINTS:
        for p in [*ep.path_params, *ep.query_params]:
            assert p.param_type in allowed, (ep.name, p.name)


def test_every_tool_schema_is_an_object_with_declared_required_fields():
    for tool in TOOLS:
        assert tool.input_schema["type"] == "object", tool.name
        required = set(tool.input_schema.get("required", []))
        assert required <= set(tool.input_schema["properties"]), tool.name


def test_every_endpoint_is_exposed_as_a_tool():
    assert [t.name for t in TOOLS] == [e.name for e in ALL_ENDPOINTS]


def test_input_schema_maps_params_to_json_schema():
    ep = EndpointDef(
        name="x",
        description="d",
        method="POST",
        path="/admin/realms/{realm}/things",
        path_params=[REALM],
        query_params=[
            Param("max", "limit", required=False, param_type="integer"),
            Param("kind", "kind", required=False),
        ],
        body_param=Param("data", "payload"),
    )
    assert ep.input_schema() == {
        "type": "object",
        "properties": {
            "realm": {"type": "string", "description": "Realm name"},
            "max": {"type": "integer", "description": "limit"},
            "kind": {"type": "string", "description": "kind"},
            "data": {"type": "object", "description": "payload"},
        },
        "required": ["realm", "data"],
    }


def test_input_schema_without_required_params_omits_required():
    ep = EndpointDef("x", "d", "GET", "/admin/realms")
    assert ep.input_schema() == {"type": "object", "properties": {}}


def test_extract_args_routes_values_by_location():
    ep = EndpointDef(
        name="x",
        description="d",
        method="PUT",
        path="/admin/realms/{realm}/things",
        path_params=[REALM],
        query_params=[Param("max", "limit", required=False, param_type="integer")],
        body_param=Param("data", "payload"),
    )
    path, query, body = ep.extract_args(
        {"realm": "r", "max": 5, "data": {"k": 1}, "unknown": "ignored"}
    )
    assert (path, query, body) == ({"realm": "r"}, {"max": 5}, {"k": 1})


def test_extract_args_missing_optional_values():
    ep = EndpointDef(
        "x",
        "d",
        "GET",
        "/admin/realms/{realm}",
        path_params=[REALM],
        query_params=[Param("max", "limit", required=False)],
    )
    assert ep.extract_args({"realm": 7}) == ({"realm": "7"}, {}, None)


def test_readme_tool_counts_match_registered_endpoints():
    readme = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")
    total = len(ALL_ENDPOINTS)
    assert f"**{total}**" in readme
    assert f"{total} tools" in readme
    assert f"All {total} Keycloak" in readme
    rows = re.findall(r"^\| (?!\*\*|Category|-)[^|]+\| (\d+)\s*\|$", readme, re.M)
    assert sum(map(int, rows)) == total


def test_non_json_endpoints_are_declared_explicitly():
    by_type: dict[str, set[str]] = {}
    for e in ALL_ENDPOINTS:
        if e.content_type:
            by_type.setdefault(e.content_type, set()).add(e.name)
    assert by_type == {
        "application/x-www-form-urlencoded": {
            "invite_user_to_organization",
            "invite_existing_user_to_organization",
        },
        "text/plain": {"set_realm_localization_text", "update_user_credential_label"},
        "multipart/form-data": {
            "upload_client_certificate_only",
            "upload_client_certificate_and_key",
            "upload_identity_provider_certificate",
        },
    }


def test_text_plain_endpoints_expose_a_string_body():
    ep = next(e for e in ALL_ENDPOINTS if e.name == "set_realm_localization_text")
    assert ep.input_schema()["properties"]["text_value"]["type"] == "string"


def test_version_notes_use_a_known_format():
    noted = [e for e in ALL_ENDPOINTS if "Requires Keycloak" in e.description]
    assert noted
    for e in noted:
        assert re.search(r"Requires Keycloak \d+(\.\d+)?\+\.$", e.description), e.name
