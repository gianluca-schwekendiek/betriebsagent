"""bedrock-check: it reads profiles and agreements of every task's model, never calls a model."""

from typing import Any

from botocore.exceptions import ClientError

from app.agent.cli import EU_REGIONS, check
from app.core.settings import Settings

HAIKU_55 = "eu.anthropic.claude-haiku-5-5"
HAIKU_45 = "eu.anthropic.claude-haiku-4-5-20251001-v1:0"


def _denied(operation: str) -> ClientError:
    return ClientError({"Error": {"Code": "AccessDeniedException", "Message": "x"}}, operation)


class FakeBedrock:
    """Answers like the Bedrock control plane; records which models were asked for."""

    def __init__(self, regions: dict[str, list[str]], agreement: str = "AVAILABLE") -> None:
        self.regions = regions
        self.agreement = agreement
        self.availability_calls: list[str] = []

    def get_inference_profile(self, inferenceProfileIdentifier: str) -> dict[str, Any]:  # noqa: N803
        if inferenceProfileIdentifier not in self.regions:
            raise _denied("GetInferenceProfile")
        base = inferenceProfileIdentifier.removeprefix("eu.")
        models = [
            {"modelArn": f"arn:aws:bedrock:{region}::foundation-model/{base}"}
            for region in self.regions[inferenceProfileIdentifier]
        ]
        return {"status": "ACTIVE", "models": models}

    def get_foundation_model_availability(self, modelId: str) -> dict[str, Any]:  # noqa: N803
        self.availability_calls.append(modelId)
        if self.agreement == "denied":
            raise _denied("GetFoundationModelAvailability")
        return {"agreementAvailability": {"status": self.agreement}}

    def get_account_data_retention(self) -> dict[str, Any]:
        return {"mode": "inherit"}


def _run(settings: Settings, client: FakeBedrock) -> tuple[int, str]:
    lines: list[str] = []
    code = check(settings, client, lines.append)
    return code, "".join(lines)


def test_checks_the_model_of_the_task_and_its_agreement() -> None:
    client = FakeBedrock({HAIKU_45: sorted(EU_REGIONS)})
    settings = Settings(
        agent_model_support=HAIKU_45,
        agent_model_triage=HAIKU_45,
        agent_model_invoice=HAIKU_45,
        agent_model_phone=HAIKU_45,
        agent_model_mail=HAIKU_45,
    )
    code, output = _run(settings, client)
    assert code == 0
    assert f"profile: {HAIKU_45} (tasks: support, triage, invoice, phone, mail)\n" in output
    assert "agreement: AVAILABLE\n" in output
    assert output.endswith("result: all destinations are in the EU\n")
    assert client.availability_calls == ["anthropic.claude-haiku-4-5-20251001-v1:0"]


def test_a_missing_agreement_is_shown_but_does_not_change_the_result() -> None:
    client = FakeBedrock({HAIKU_55: ["eu-central-1"]}, agreement="NOT_AVAILABLE")
    code, output = _run(Settings(), client)
    assert (code, "agreement: NOT_AVAILABLE\n" in output) == (0, True)


def test_an_unreadable_agreement_is_reported_with_its_code() -> None:
    client = FakeBedrock({HAIKU_55: ["eu-central-1"]}, agreement="denied")
    code, output = _run(Settings(), client)
    assert (code, "agreement: not readable (AccessDeniedException)\n" in output) == (0, True)


def test_a_destination_outside_the_eu_stops() -> None:
    client = FakeBedrock({HAIKU_55: ["eu-central-1", "eu-west-2"]})
    code, output = _run(Settings(), client)
    assert (code, output.endswith("result: STOP, not all destinations are in the EU\n")) == (
        1,
        True,
    )


def test_an_openai_model_runs_in_the_region_of_the_call() -> None:
    gpt_oss = "openai.gpt-oss-120b-1:0"
    # No profile is readable: a profile lookup would stop the check.
    client = FakeBedrock({})
    code, output = _run(Settings(agent_model=gpt_oss), client)
    assert code == 0
    assert f"model: {gpt_oss} (tasks: support, triage, invoice, phone, mail)\n" in output
    assert "destinations: eu-central-1 (in-region)\nagreement: AVAILABLE\n" in output
    assert client.availability_calls == [gpt_oss]
    code, output = _run(Settings(agent_model=gpt_oss, bedrock_region="eu-west-2"), client)
    assert (code, "result: STOP" in output) == (1, True)


def test_an_unreadable_profile_stops() -> None:
    code, output = _run(Settings(), FakeBedrock({}))
    assert code == 1
    assert "destinations: not readable (AccessDeniedException)\n" in output
    assert "result: STOP" in output


def test_a_model_on_vertex_ai_is_left_to_vertex_check() -> None:
    """Bedrock knows no profile of a Vertex model; bedrock-check names it and skips it (0062)."""
    sonnet = "vertex:eu:claude-sonnet-5-5"
    client = FakeBedrock({HAIKU_45: sorted(EU_REGIONS)})
    settings = Settings(agent_model=HAIKU_45, agent_model_invoice=sonnet)
    code, output = _run(settings, client)
    assert code == 0
    assert f"model: {sonnet} (tasks: invoice): Vertex AI, see vertex-check\n" in output
    assert f"profile: {HAIKU_45} (tasks: support, triage, phone, mail)\n" in output
    assert client.availability_calls == ["anthropic.claude-haiku-4-5-20251001-v1:0"]
