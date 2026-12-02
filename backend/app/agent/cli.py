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

from app.agent.providers import BEDROCK_KEY_NAME, check_model_settings
from app.agent.types import AgentConfigurationError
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


def check(settings: Settings, client: Any, write: Callable[[str], object]) -> int:
    write(f"region: {settings.bedrock_region}\nprofile: {settings.bedrock_model}\n")
    try:
        profile = client.get_inference_profile(inferenceProfileIdentifier=settings.bedrock_model)
    except (ClientError, BotoCoreError) as exc:
        write(f"destinations: not readable ({_error_code(exc)})\n")
        return 1
    arns = [str(model["modelArn"]) for model in profile["models"]]
    regions = {arn.split(":")[_ARN_REGION_INDEX] for arn in arns}
    write(f"status: {profile['status']}\ndestinations: {', '.join(sorted(regions))}\n")
    try:
        retention = str(client.get_account_data_retention()["mode"])
    except (ClientError, BotoCoreError) as exc:
        retention = f"not readable ({_error_code(exc)})"
    write(f"data retention of the account in this region: {retention}\n")
    if not regions or not regions <= EU_REGIONS:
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
        key = settings.read_bedrock_secret(BEDROCK_KEY_NAME).get_secret_value()
    except AgentConfigurationError as exc:
        sys.stderr.write(f"invalid settings: {exc}\n")
        return 2
    except SecretNotFoundError:
        sys.stderr.write("no API key stored, see docs/BEDROCK.md\n")
        return 2
    return check(settings, _client(settings, key), sys.stdout.write)


if __name__ == "__main__":
    sys.exit(main())
