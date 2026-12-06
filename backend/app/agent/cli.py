"""Check the Bedrock access: `python -m app.agent.cli bedrock-check`.

Calls no model, so it costs nothing and accepts no model terms. Never prints the API key.

Exit codes: 0 all destinations are in the EU, 1 check failed, 2 invalid settings or no key.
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
from app.agent.providers import IN_REGION_PROVIDERS, check_model_settings, model_id_for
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
        if model_id.partition(".")[0] in IN_REGION_PROVIDERS:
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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.agent.cli")
    parser.add_argument("command", choices=["bedrock-check"])
    parser.parse_args(argv)
    settings = get_settings()
    try:
        check_model_settings(settings.model_copy(update={"agent_model_mode": "bedrock"}))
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


if __name__ == "__main__":
    sys.exit(main())
