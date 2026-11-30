from . import REALM, EndpointDef, Param

RESOURCE_ID = Param("resource_id", "Resource ID")
WORKFLOW_ID = Param("workflow_id", "Workflow ID")
TYPE = Param("type", "Resource type the workflow applies to, e.g. USERS or CLIENTS")

ENDPOINTS: list[EndpointDef] = [
    EndpointDef(
        name="list_workflows",
        description="List workflows. Requires Keycloak 26.5+.",
        method="GET",
        path="/admin/realms/{realm}/workflows",
        path_params=[REALM],
        query_params=[
            Param(
                "exact",
                "Boolean which defines whether the param 'search' must match exactly or not",
                required=False,
                param_type="boolean",
            ),
            Param(
                "first",
                "The position of the first result to be processed (pagination offset)",
                required=False,
                param_type="integer",
            ),
            Param(
                "max",
                "The maximum number of results to be returned - defaults to 10",
                required=False,
                param_type="integer",
            ),
            Param(
                "search",
                "A String representing the workflow name - either partial or exact",
                required=False,
            ),
        ],
        body_param=None,
    ),
    EndpointDef(
        name="create_workflow",
        description="Create workflow. Requires Keycloak 26.5+.",
        method="POST",
        path="/admin/realms/{realm}/workflows",
        path_params=[REALM],
        query_params=[],
        body_param=Param(
            "workflow_data", "Workflow representation", param_type="object"
        ),
    ),
    EndpointDef(
        name="migrate_workflow_scheduled_resources",
        description="Migrate scheduled resources from one step to another. Requires Keycloak 26.6+.",
        method="POST",
        path="/admin/realms/{realm}/workflows/migrate",
        path_params=[REALM],
        query_params=[
            Param(
                "from",
                "A String representing the id of the step to migrate from",
                required=False,
            ),
            Param(
                "to",
                "A String representing the id of the step to migrate to",
                required=False,
            ),
        ],
        body_param=None,
    ),
    EndpointDef(
        name="list_resource_scheduled_workflows",
        description="List scheduled workflows for resource. Requires Keycloak 26.5+.",
        method="GET",
        path="/admin/realms/{realm}/workflows/scheduled/{resource_id}",
        path_params=[REALM, RESOURCE_ID],
        query_params=[],
        body_param=None,
    ),
    EndpointDef(
        name="get_workflow",
        description="Get workflow. Requires Keycloak 26.5+.",
        method="GET",
        path="/admin/realms/{realm}/workflows/{workflow_id}",
        path_params=[REALM, WORKFLOW_ID],
        query_params=[
            Param(
                "includeId",
                "Indicates whether the workflow and step ids should be included in the representation or not - defaults to true",
                required=False,
                param_type="boolean",
            ),
        ],
        body_param=None,
    ),
    EndpointDef(
        name="update_workflow",
        description="Update workflow. Requires Keycloak 26.5+.",
        method="PUT",
        path="/admin/realms/{realm}/workflows/{workflow_id}",
        path_params=[REALM, WORKFLOW_ID],
        query_params=[],
        body_param=Param(
            "workflow_data", "Workflow representation", param_type="object"
        ),
    ),
    EndpointDef(
        name="delete_workflow",
        description="Delete workflow. Requires Keycloak 26.5+.",
        method="DELETE",
        path="/admin/realms/{realm}/workflows/{workflow_id}",
        path_params=[REALM, WORKFLOW_ID],
        query_params=[],
        body_param=None,
    ),
    EndpointDef(
        name="activate_workflow_for_resource",
        description="Activate workflow for resource. Requires Keycloak 26.5+.",
        method="POST",
        path="/admin/realms/{realm}/workflows/{workflow_id}/activate/{type}/{resource_id}",
        path_params=[REALM, WORKFLOW_ID, TYPE, RESOURCE_ID],
        query_params=[
            Param(
                "notBefore",
                "Optional value representing the time to schedule the first workflow step. The value is either an integer representing the seconds from now, an integer followed by 'ms' representing milliseconds from now, or an ISO-8601 date string",
                required=False,
            ),
        ],
        body_param=None,
    ),
    EndpointDef(
        name="deactivate_workflow_for_resource",
        description="Deactivate workflow for resource. Requires Keycloak 26.5+.",
        method="POST",
        path="/admin/realms/{realm}/workflows/{workflow_id}/deactivate/{type}/{resource_id}",
        path_params=[REALM, WORKFLOW_ID, TYPE, RESOURCE_ID],
        query_params=[],
        body_param=None,
    ),
]
