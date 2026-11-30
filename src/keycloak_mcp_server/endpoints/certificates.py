from . import REALM, EndpointDef, Param

CLIENT_UUID = Param("client_uuid", "Client UUID")
ATTR = Param("attr", "Certificate attribute name")

ENDPOINTS: list[EndpointDef] = [
    EndpointDef(
        name="download_client_keystore",
        description="Download the keystore file for a client certificate, using the provided keystore configuration.",
        method="POST",
        path="/admin/realms/{realm}/clients/{client_uuid}/certificates/{attr}/download",
        path_params=[REALM, CLIENT_UUID, ATTR],
        query_params=[],
        body_param=Param("config", "Keystore configuration", param_type="object"),
    ),
    EndpointDef(
        name="generate_and_download_client_keypair",
        description="Generate a new keypair and certificate for the client, and download the resulting keystore.",
        method="POST",
        path="/admin/realms/{realm}/clients/{client_uuid}/certificates/{attr}/generate-and-download",
        path_params=[REALM, CLIENT_UUID, ATTR],
        query_params=[],
        body_param=Param("config", "Keystore configuration", param_type="object"),
    ),
    EndpointDef(
        name="generate_client_certificate",
        description="Generate a new certificate and keypair for a client attribute.",
        method="POST",
        path="/admin/realms/{realm}/clients/{client_uuid}/certificates/{attr}/generate",
        path_params=[REALM, CLIENT_UUID, ATTR],
        query_params=[],
        body_param=None,
    ),
    EndpointDef(
        name="get_client_key_info",
        description="Get key information for a client certificate attribute, including certificate and key metadata.",
        method="GET",
        path="/admin/realms/{realm}/clients/{client_uuid}/certificates/{attr}",
        path_params=[REALM, CLIENT_UUID, ATTR],
        query_params=[],
        body_param=None,
    ),
    EndpointDef(
        name="upload_client_certificate_only",
        description="Upload only a certificate for a client attribute, without updating the private key.",
        method="POST",
        path="/admin/realms/{realm}/clients/{client_uuid}/certificates/{attr}/upload-certificate",
        path_params=[REALM, CLIENT_UUID, ATTR],
        query_params=[],
        body_param=Param(
            "upload",
            'Multipart form fields: file (certificate content as text, or file_base64 for binary content) and keystoreFormat ("Certificate PEM", "Public Key PEM" or "JSON Web Key Set")',
            param_type="object",
        ),
        content_type="multipart/form-data",
    ),
    EndpointDef(
        name="upload_client_certificate_and_key",
        description="Upload a certificate and its private key for a client attribute.",
        method="POST",
        path="/admin/realms/{realm}/clients/{client_uuid}/certificates/{attr}/upload",
        path_params=[REALM, CLIENT_UUID, ATTR],
        query_params=[],
        body_param=Param(
            "upload",
            'Multipart form fields: file (keystore content as text, or file_base64 for binary content such as JKS/PKCS12), keystoreFormat ("JKS", "PKCS12", "PEM"...), keyAlias, keyPassword, storePassword',
            param_type="object",
        ),
        content_type="multipart/form-data",
    ),
    EndpointDef(
        name="upload_identity_provider_certificate",
        description="Uploads a certificate, prepares the jwks or public key associated, and returns the certificate representation. Requires Keycloak 26.5+.",
        method="POST",
        path="/admin/realms/{realm}/identity-provider/upload-certificate",
        path_params=[REALM],
        query_params=[],
        body_param=Param(
            "upload",
            "Multipart form fields: file (certificate or JWKS content as text, or file_base64 for binary content)",
            param_type="object",
        ),
        content_type="multipart/form-data",
    ),
]
