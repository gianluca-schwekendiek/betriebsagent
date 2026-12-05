"""Signing in at AWS for Bedrock: with the API key or with IAM Roles Anywhere.

Locally, the Bedrock API key (decision 0023) is read for every run, so a new key works without a
restart. On the server, the API signs in with its certificate (decision 0045): the AWS profile
"bedrock" names aws_signing_helper as credential_process, and boto3 runs it again only shortly
before the short-lived credentials expire. No long-term key lies on the server.
"""

from functools import lru_cache
from typing import Any, Final

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError
from pydantic_ai.providers.bedrock import BedrockProvider

from app.agent.types import AgentConfigurationError
from app.core.settings import SecretNotFoundError, Settings

BEDROCK_KEY_NAME: Final = "bedrock_api_key"
# The profile that ops/aws/identity.py writes into AWS_CONFIG_FILE.
AWS_PROFILE: Final = "bedrock"


@lru_cache(maxsize=1)
def _roles_anywhere_session() -> boto3.Session:
    """One session per process: its credentials are cached and refreshed before they expire."""
    try:
        return boto3.Session(profile_name=AWS_PROFILE)
    except BotoCoreError as exc:
        msg = f"no AWS profile for IAM Roles Anywhere ({type(exc).__name__}), see OPERATIONS.md"
        raise AgentConfigurationError(msg) from None


def api_key(settings: Settings) -> str:
    try:
        return settings.read_bedrock_secret(BEDROCK_KEY_NAME).get_secret_value()
    except SecretNotFoundError:
        msg = "no Bedrock API key"
        raise AgentConfigurationError(msg) from None


def roles_anywhere_client(settings: Settings, service: str) -> Any:
    """A boto3 client in the Bedrock region, signed in with the server's certificate. One attempt
    per call, as with the API key: the limits and the history would only show one call."""
    config = Config(
        connect_timeout=settings.bedrock_connect_timeout_seconds,
        read_timeout=settings.bedrock_read_timeout_seconds,
        retries={"total_max_attempts": 1},
    )
    session = _roles_anywhere_session()
    try:
        return session.client(service, region_name=settings.bedrock_region, config=config)
    except BotoCoreError as exc:
        msg = f"no AWS client for IAM Roles Anywhere ({type(exc).__name__})"
        raise AgentConfigurationError(msg) from None


def bedrock_provider(settings: Settings) -> BedrockProvider:
    """The provider for models and embeddings, signed in the configured way."""
    if settings.bedrock_auth == "roles_anywhere":
        return BedrockProvider(bedrock_client=roles_anywhere_client(settings, "bedrock-runtime"))
    return BedrockProvider(
        api_key=api_key(settings),
        region_name=settings.bedrock_region,
        aws_connect_timeout=settings.bedrock_connect_timeout_seconds,
        aws_read_timeout=settings.bedrock_read_timeout_seconds,
    )
