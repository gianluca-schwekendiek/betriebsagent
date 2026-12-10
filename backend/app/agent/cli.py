"""Check the access to the models: `python -m app.agent.cli bedrock-check` or `vertex-check`.

Calls no model, so it costs nothing and accepts no model terms. Never prints a key or a token.

Exit codes: 0 all destinations are in the EU and the sign-in works, 1 check failed, 2 invalid
settings or no key.
"""

import argparse
import os
import sys
from collections.abc import Callable, Sequence
from typing import Any, Final

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.agent.aws import BEDROCK_KEY_NAME, roles_anywhere_client
from app.agent.google import (
    credential_kind,
    is_vertex_model,
    key_project,
    parse_vertex_id,
    sign_in,
)
from app.agent.providers import (
    IN_REGION_PROVIDERS,
    allowed_models,
    check_model_settings,
    model_id_for,
    stays_in_the_eu,
)
from app.agent.types import AGENT_TASKS, AgentConfigurationError
from app.core.settings import SecretNotFoundError, Settings, get_settings

# AWS regions in EU member states. Zurich (eu-central-2) and London (eu-west-2) are not in the EU.
EU_REGIONS: Final = frozenset(
    {"eu-central-1", "eu-north-1", "eu-south-1", "eu-south-2", "eu-west-1", "eu-west-3"}
)
_ARN_REGION_INDEX: Final = 3


def _client(settings: Settings, key: str) -> Any:
    # boto3 only accepts Bedrock API keys from the environment. This process ends after the check.
    os.environ["AWS_BEARER_TOKEN_BEDROCK"] = key
    config = Config(
        connect_timeout=settings.bedrock_connect_timeout_seconds,
        read_timeout=settings.bedrock_read_timeout_seconds,
    )
    return boto3.client("bedrock", region_name=settings.bedrock_region, config=config)


def _error_code(error: Exception) -> str:
    """Only the code: messages can contain account IDs and names."""
    if isinstance(error, ClientError):
        return str(error.response.get("Error", {}).get("Code", "unknown"))
    return type(error).__name__


def _agreement(client: Any, model_ids: set[str]) -> str:
    """Whether the Marketplace agreement exists. Without it, AWS refuses every call."""
    states: list[str] = []
    for model_id in sorted(model_ids):
        try:
            availability = client.get_foundation_model_availability(modelId=model_id)
            states.append(str(availability["agreementAvailability"]["status"]))
        except (ClientError, BotoCoreError) as exc:
            states.append(f"not readable ({_error_code(exc)})")
    return ", ".join(sorted(set(states)))


def _check_profile(client: Any, profile_id: str, write: Callable[[str], object]) -> bool:
    """True if the profile is readable and routes only to regions in the EU."""
    try:
        profile = client.get_inference_profile(inferenceProfileIdentifier=profile_id)
    except (ClientError, BotoCoreError) as exc:
        write(f"destinations: not readable ({_error_code(exc)})\n")
        return False
    arns = [str(model["modelArn"]) for model in profile["models"]]
    regions = {arn.split(":")[_ARN_REGION_INDEX] for arn in arns}
    write(f"status: {profile['status']}\ndestinations: {', '.join(sorted(regions))}\n")
    write(f"agreement: {_agreement(client, {arn.split('/', 1)[1] for arn in arns})}\n")
    return bool(regions) and regions <= EU_REGIONS


def _check_in_region(
    client: Any, settings: Settings, model_id: str, write: Callable[[str], object]
) -> bool:
    """A model without a geographic prefix runs in the region of the call (decision 0052)."""
    write(f"destinations: {settings.bedrock_region} (in-region)\n")
    write(f"agreement: {_agreement(client, {model_id})}\n")
    return settings.bedrock_region in EU_REGIONS


def check(settings: Settings, client: Any, write: Callable[[str], object]) -> int:
    """Checks the model of every task. Exit code 0 only if all of them stay in the EU."""
    write(f"region: {settings.bedrock_region}\n")
    tasks_of: dict[str, list[str]] = {}
    for task in AGENT_TASKS:
        tasks_of.setdefault(model_id_for(settings, task), []).append(task)
    in_eu = True
    for model_id, tasks in sorted(tasks_of.items()):
        if is_vertex_model(model_id):
            write(f"model: {model_id} (tasks: {', '.join(tasks)}): Vertex AI, see vertex-check\n")
        elif model_id.partition(".")[0] in IN_REGION_PROVIDERS:
            write(f"model: {model_id} (tasks: {', '.join(tasks)})\n")
            in_eu = _check_in_region(client, settings, model_id, write) and in_eu
        else:
            write(f"profile: {model_id} (tasks: {', '.join(tasks)})\n")
            in_eu = _check_profile(client, model_id, write) and in_eu
    try:
        retention = str(client.get_account_data_retention()["mode"])
    except (ClientError, BotoCoreError) as exc:
        retention = f"not readable ({_error_code(exc)})"
    write(f"data retention of the account in this region: {retention}\n")
    if not in_eu:
        write("result: STOP, not all destinations are in the EU\n")
        return 1
    write("result: all destinations are in the EU\n")
    return 0


def vertex_check(settings: Settings, write: Callable[[str], object]) -> int:
    """Checks project, sign-in and the Vertex models of the tasks (decision 0062)."""
    write(f"project: {settings.vertex_project}\nsign-in: {credential_kind(settings)}\n")
    allowed = allowed_models(settings)
    tasks_of: dict[str, list[str]] = {}
    for task in AGENT_TASKS:
        tasks_of.setdefault(model_id_for(settings, task), []).append(task)
    vertex_models = sorted({m for m in allowed | set(tasks_of) if is_vertex_model(m)})
    usable = True
    for model_id in vertex_models:
        parsed = parse_vertex_id(model_id)
        location = parsed.location if parsed else "invalid"
        tasks = ", ".join(tasks_of.get(model_id, [])) or "none"
        listed = "yes" if model_id in allowed else "no"
        write(f"model: {model_id} (location: {location}, tasks: {tasks}, allowed: {listed})\n")
        usable = usable and stays_in_the_eu(model_id) and model_id in allowed
    if not vertex_models:
        write("no Vertex model is allowed or used by a task\n")
    project = key_project(settings)
    if project is not None and project != settings.vertex_project:
        write("key: belongs to another project than VERTEX_PROJECT\n")
        usable = False
    result = sign_in(settings)
    write(f"token: {result}\n")
    if result != "ok" or not usable:
        write("result: STOP, see docs/VERTEX.md\n")
        return 1
    write("result: sign-in works, all Vertex models stay in the EU\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.agent.cli")
    parser.add_argument("command", choices=["bedrock-check", "vertex-check"])
    args = parser.parse_args(argv)
    settings = get_settings()
    if args.command == "vertex-check":
        return _vertex_main(settings)
    try:
        check_model_settings(settings.model_copy(update={"agent_model_mode": "live"}))
        if settings.bedrock_auth == "roles_anywhere":
            # With the server's certificate (decision 0045); no key on the server.
            client = roles_anywhere_client(settings, "bedrock")
        else:
            key = settings.read_bedrock_secret(BEDROCK_KEY_NAME).get_secret_value()
            client = _client(settings, key)
    except AgentConfigurationError as exc:
        sys.stderr.write(f"invalid settings: {exc}\n")
        return 2
    except SecretNotFoundError:
        sys.stderr.write("no API key stored, see docs/BEDROCK.md\n")
        return 2
    return check(settings, client, sys.stdout.write)


def _vertex_main(settings: Settings) -> int:
    try:
        check_model_settings(settings.model_copy(update={"agent_model_mode": "live"}))
        if not settings.vertex_project:
            msg = "vertex_project is not set"
            raise AgentConfigurationError(msg)
        return vertex_check(settings, sys.stdout.write)
    except AgentConfigurationError as exc:
        sys.stderr.write(f"invalid settings: {exc}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
