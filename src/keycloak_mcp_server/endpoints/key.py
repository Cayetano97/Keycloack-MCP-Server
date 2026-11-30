from . import REALM, EndpointDef

ENDPOINTS: list[EndpointDef] = [
    EndpointDef(
        name="get_realm_keys",
        description="Get the keys for the realm, including active and passive keys and their details.",
        method="GET",
        path="/admin/realms/{realm}/keys",
        path_params=[REALM],
        query_params=[],
        body_param=None,
    ),
]
