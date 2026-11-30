import pytest

from keycloak_mcp_server.config import KeycloakConfig

ENV_VARS = [
    "KEYCLOAK_URL",
    "KEYCLOAK_ADMIN_REALM",
    "KEYCLOAK_CLIENT_ID",
    "KEYCLOAK_CLIENT_SECRET",
    "KEYCLOAK_ADMIN_USERNAME",
    "KEYCLOAK_ADMIN_PASSWORD",
    "KEYCLOAK_VERIFY_SSL",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch):
    for var in ENV_VARS:
        monkeypatch.delenv(var, raising=False)


def test_config_uses_documented_defaults():
    config = KeycloakConfig()
    assert config.base_url == "http://localhost:8080"
    assert config.admin_realm == "master"
    assert config.client_id == "admin-cli"
    assert config.client_secret == ""
    assert config.username == ""
    assert config.password == ""
    assert config.verify_ssl is True
    assert config.use_client_credentials is False


def test_config_reads_every_value_from_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("KEYCLOAK_URL", "https://sso.example.com")
    monkeypatch.setenv("KEYCLOAK_ADMIN_REALM", "ops")
    monkeypatch.setenv("KEYCLOAK_CLIENT_ID", "svc")
    monkeypatch.setenv("KEYCLOAK_CLIENT_SECRET", "shh")
    monkeypatch.setenv("KEYCLOAK_ADMIN_USERNAME", "alice")
    monkeypatch.setenv("KEYCLOAK_ADMIN_PASSWORD", "pw")
    config = KeycloakConfig()
    assert config.base_url == "https://sso.example.com"
    assert config.admin_realm == "ops"
    assert config.client_id == "svc"
    assert config.client_secret == "shh"
    assert config.username == "alice"
    assert config.password == "pw"
    assert config.use_client_credentials is True


@pytest.mark.parametrize(
    ("value", "expected"),
    [("true", True), ("TRUE", True), ("false", False), ("False", False), ("0", False)],
)
def test_verify_ssl_accepts_only_true_case_insensitively(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: bool
):
    monkeypatch.setenv("KEYCLOAK_VERIFY_SSL", value)
    assert KeycloakConfig().verify_ssl is expected


def test_token_url_is_built_from_base_url_and_admin_realm():
    config = KeycloakConfig(base_url="http://kc.test", admin_realm="ops")
    assert config.token_url == "http://kc.test/realms/ops/protocol/openid-connect/token"
