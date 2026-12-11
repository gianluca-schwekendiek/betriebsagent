"""Claude on Google Vertex AI (decision 0062): model IDs, the EU rule and signing in at Google.

A Vertex model ID names its location: `vertex:eu:claude-sonnet-5-5`. Only the multi-region `eu`
is allowed; Google keeps it to EU member states. Bedrock IDs have no such prefix.

Locally, the API reads a credentials file for every run, so new ones work without a restart: the
user credentials of `vertex-login` (Application Default Credentials of your Google account) or the
key of a service account from `vertex-key`. On the server, it signs in with its certificate
through Workload Identity Federation: the
credential configuration written by `aws-identity configure-google` points to the server's
certificate, and google-auth exchanges it for a short-lived token only shortly before the last one
expires. No long-term key lies on the server.
"""

import json
import re
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from typing import Any, Final

import google.auth.transport.requests
import httpx2
from anthropic import AsyncAnthropicVertex
from google.auth import identity_pool
from google.auth.exceptions import GoogleAuthError
from google.oauth2 import credentials as user_credentials
from google.oauth2 import service_account
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.settings import ModelSettings

from app.agent.types import AgentConfigurationError
from app.core.settings import SecretNotFoundError, Settings

VERTEX_PREFIX: Final = "vertex:"
# Written by vertex-login (your Google account) or vertex-key (a service account), docs/VERTEX.md.
VERTEX_CREDENTIALS_NAME: Final = "credentials.json"
_CREDENTIAL_TYPES: Final = frozenset({"service_account", "authorized_user"})
# Written by `aws-identity configure-google` into the same directory.
VERTEX_CREDENTIAL_CONFIG: Final = "credential_config.json"
_SCOPES: Final = ("https://www.googleapis.com/auth/cloud-platform",)
# The only allowed location and its endpoint. Fixed here, so no environment variable of the SDK
# (ANTHROPIC_VERTEX_BASE_URL, CLOUD_ML_REGION) can send a call elsewhere.
VERTEX_LOCATION: Final = "eu"
_ENDPOINTS: Final = {VERTEX_LOCATION: "https://aiplatform.eu.rep.googleapis.com/v1"}
# Multi-region endpoints cost 10 % more than the global one; the price table of Pydantic AI only
# knows the global prices (docs/VERTEX.md).
MULTI_REGION_SURCHARGE: Final = Decimal("1.10")
_VERTEX_ID: Final = re.compile(
    r"vertex:(?P<location>[a-z0-9-]+):(?P<model>claude-[a-z0-9][a-z0-9.-]*(?:@[0-9]{8})?)"
)


@dataclass(frozen=True, slots=True)
class VertexModelId:
    location: str
    model: str


def is_vertex_model(model_id: str) -> bool:
    return model_id.startswith(VERTEX_PREFIX)


def parse_vertex_id(model_id: str) -> VertexModelId | None:
    """The parts of a Vertex model ID; None without the form vertex:<location>:claude-…"""
    found = _VERTEX_ID.fullmatch(model_id)
    if found is None:
        return None
    return VertexModelId(location=found["location"], model=found["model"])


def vertex_stays_in_the_eu(model_id: str) -> bool:
    parsed = parse_vertex_id(model_id)
    return parsed is not None and parsed.location in _ENDPOINTS


def _stored_info(settings: Settings) -> dict[str, Any]:
    """The stored credentials: those of your Google account or the key of a service account.
    Other types, for example a configuration that runs a program, are refused."""
    try:
        text = settings.read_vertex_secret(VERTEX_CREDENTIALS_NAME).get_secret_value()
    except SecretNotFoundError:
        msg = "no Vertex credentials, see docs/VERTEX.md"
        raise AgentConfigurationError(msg) from None
    try:
        info = json.loads(text)
    except ValueError:
        msg = "the Vertex credentials are not JSON"
        raise AgentConfigurationError(msg) from None
    if not isinstance(info, dict) or info.get("type") not in _CREDENTIAL_TYPES:
        msg = "the Vertex credentials are not those of a Google account or a service account"
        raise AgentConfigurationError(msg)
    return info


def _stored_credentials(settings: Settings) -> Any:
    info = _stored_info(settings)
    # google-auth has no type hints for these functions.
    try:
        if info["type"] == "authorized_user":
            # Your account: the token has the scopes of the login (cloud-platform among them).
            return user_credentials.Credentials.from_authorized_user_info(info)  # type: ignore[no-untyped-call]
        return service_account.Credentials.from_service_account_info(  # type: ignore[no-untyped-call]
            info, scopes=_SCOPES
        )
    except (GoogleAuthError, ValueError) as exc:
        msg = f"the Vertex credentials cannot be used ({type(exc).__name__})"
        raise AgentConfigurationError(msg) from None


def credential_kind(settings: Settings) -> str:
    """What signs in, without naming the account: for vertex-check."""
    if settings.vertex_auth == "workload_identity":
        return "server certificate"
    if _stored_info(settings)["type"] == "authorized_user":
        return "Google account (Application Default Credentials)"
    return "service account"


@lru_cache(maxsize=1)
def _federated_credentials(path: str) -> Any:
    """One set of credentials per process: google-auth keeps the token until shortly before it
    expires and then exchanges the certificate again. Only this one type of configuration is
    loaded, as Google advises."""
    try:
        return identity_pool.Credentials.from_file(  # type: ignore[no-untyped-call]
            path, scopes=list(_SCOPES)
        )
    except (GoogleAuthError, OSError, ValueError) as exc:
        msg = f"no Google configuration for the server's certificate ({type(exc).__name__})"
        raise AgentConfigurationError(msg) from None


def vertex_credentials(settings: Settings) -> Any:
    """The Google credentials, signed in the configured way."""
    if settings.vertex_auth == "workload_identity":
        return _federated_credentials(str(settings.vertex_secrets_dir / VERTEX_CREDENTIAL_CONFIG))
    return _stored_credentials(settings)


def key_project(settings: Settings) -> str | None:
    """The project of a stored key of a service account; None for your Google account and on the
    server, which belong to no project."""
    if settings.vertex_auth == "workload_identity":
        return None
    info = _stored_info(settings)
    project = info.get("project_id") if info["type"] == "service_account" else None
    return project if isinstance(project, str) else None


def sign_in(settings: Settings) -> str:
    """Gets a token from Google, which calls no model. Returns "ok" or the type of the error:
    messages can contain project and account names."""
    credentials = vertex_credentials(settings)
    try:
        credentials.refresh(google.auth.transport.requests.Request())
    except GoogleAuthError as exc:
        return type(exc).__name__
    return "ok" if credentials.token else "no token"


def vertex_client(settings: Settings, location: str) -> AsyncAnthropicVertex:
    """One attempt per call, as on Bedrock: the limits and the history would only show one."""
    if not settings.vertex_project:
        msg = "vertex_project is not set"
        raise AgentConfigurationError(msg)
    base_url = _ENDPOINTS.get(location)
    if base_url is None:
        msg = "the location of the Vertex model is not allowed"
        raise AgentConfigurationError(msg)
    return AsyncAnthropicVertex(
        region=location,
        project_id=settings.vertex_project,
        credentials=vertex_credentials(settings),
        base_url=base_url,
        max_retries=0,
        timeout=httpx2.Timeout(
            settings.vertex_read_timeout_seconds,
            connect=settings.vertex_connect_timeout_seconds,
        ),
    )


class VertexModel(WrapperModel):
    """Claude on Vertex under its full ID, with the surcharge of the multi-region in its cost."""

    def __init__(self, model_id: str, wrapped: AnthropicModel) -> None:
        super().__init__(wrapped)
        self._model_id = model_id

    @property
    def model_name(self) -> str:
        return self._model_id

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        response = await super().request(messages, model_settings, model_request_parameters)
        usage = response.usage
        if usage.cost is None and not usage.unmeasured_requests:
            try:
                price = Decimal(str(response.cost().total_price))
            except LookupError, ValueError:
                return response
            usage.cost = price * MULTI_REGION_SURCHARGE
        return response


def vertex_model(settings: Settings, model_id: str) -> VertexModel:
    """A new client for every run: a new key works without a restart."""
    parsed = parse_vertex_id(model_id)
    if parsed is None:
        msg = "the Vertex model ID has no valid form"
        raise AgentConfigurationError(msg)
    provider = AnthropicProvider(anthropic_client=vertex_client(settings, parsed.location))
    return VertexModel(model_id, AnthropicModel(parsed.model, provider=provider))
