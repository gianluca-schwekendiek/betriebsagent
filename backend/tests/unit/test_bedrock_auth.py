"""Signing in at AWS (app/agent/aws.py): the API key locally, IAM Roles Anywhere on the server."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.agent import aws
from app.agent.aws import bedrock_provider, roles_anywhere_client
from app.agent.types import AgentConfigurationError
from app.core.settings import Settings

CREDENTIALS = {
    "Version": 1,
    "AccessKeyId": "ASIATESTKEY",
    "SecretAccessKey": "test-secret",
    "SessionToken": "test-token",
    "Expiration": "2099-01-01T00:00:00Z",
}


@pytest.fixture(autouse=True)
def fresh_session() -> Iterator[None]:
    aws._roles_anywhere_session.cache_clear()
    yield
    aws._roles_anywhere_session.cache_clear()


@pytest.fixture
def profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The profile aws-identity writes, with a script in place of aws_signing_helper. The
    script counts its runs."""
    runs = tmp_path / "runs"
    helper = tmp_path / "helper.sh"
    helper.write_text(
        f"#!/bin/sh\necho run >> {runs}\necho '{json.dumps(CREDENTIALS)}'\n", encoding="utf-8"
    )
    helper.chmod(0o755)
    config = tmp_path / "config"
    config.write_text(f"[profile bedrock]\ncredential_process = {helper}\n", encoding="utf-8")
    monkeypatch.setenv("AWS_CONFIG_FILE", str(config))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "none"))
    for name in ("AWS_PROFILE", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    return runs


def _roles_anywhere() -> Settings:
    return Settings(agent_model_mode="bedrock", bedrock_auth="roles_anywhere")


def test_the_server_signs_in_with_the_helper_once_per_process(profile: Path) -> None:
    first = roles_anywhere_client(_roles_anywhere(), "bedrock-runtime")
    second = roles_anywhere_client(_roles_anywhere(), "bedrock")

    credentials = first._request_signer._credentials.get_frozen_credentials()
    assert credentials.access_key == "ASIATESTKEY"
    assert second._request_signer._credentials is first._request_signer._credentials
    # boto3 runs it again only shortly before the credentials expire.
    assert profile.read_text(encoding="utf-8").splitlines() == ["run"]


def test_the_client_stays_in_the_region_and_tries_once(profile: Path) -> None:
    client = roles_anywhere_client(_roles_anywhere(), "bedrock-runtime")
    assert client.meta.region_name == "eu-central-1"
    assert client.meta.config.retries["total_max_attempts"] == 1
    assert profile.exists()


def test_the_provider_uses_that_client(profile: Path) -> None:
    provider = bedrock_provider(_roles_anywhere())
    assert provider.client.meta.service_model.service_name == "bedrock-runtime"
    assert provider.client.meta.region_name == "eu-central-1"
    assert profile.exists()


def test_without_the_profile_there_is_no_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "missing"))
    with pytest.raises(AgentConfigurationError, match="no AWS profile"):
        bedrock_provider(_roles_anywhere())


def test_locally_the_api_key_is_needed(tmp_path: Path) -> None:
    settings = Settings(agent_model_mode="bedrock", bedrock_secrets_dir=tmp_path)
    with pytest.raises(AgentConfigurationError, match="no Bedrock API key"):
        bedrock_provider(settings)
    (tmp_path / "bedrock_api_key").write_text("test-key\n", encoding="utf-8")
    assert bedrock_provider(settings).client.meta.region_name == "eu-central-1"
