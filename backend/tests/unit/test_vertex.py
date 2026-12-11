"""Claude on Google Vertex AI (decision 0062): IDs and EU rule, old setting names, sign-in with
your Google account, a service account or the server's certificate, one attempt per call, costs
with the surcharge, vertex-check and the tool vertex-key."""

import datetime
import importlib.util
import io
import json
import os
import stat
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx2
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from google.auth.exceptions import RefreshError
from google.oauth2 import credentials as user_credentials
from google.oauth2 import service_account
from pydantic_ai import models

from app.agent import google as vertex
from app.agent.benchmark import benchmark_settings, estimate_usd
from app.agent.cli import vertex_check
from app.agent.client import PydanticModelClient
from app.agent.interface import AgentAccess, AgentResult, AgentStep, AgentTask, DayCosts
from app.agent.providers import (
    build_model,
    check_model_settings,
    model_label,
    selectable_models,
    stays_in_the_eu,
)
from app.agent.types import AgentConfigurationError
from app.core.settings import Settings

PROJECT = "vertex-testprojekt"
SONNET = "vertex:eu:claude-sonnet-5-5"
HAIKU_45 = "eu.anthropic.claude-haiku-4-5-20251001-v1:0"
pytestmark = pytest.mark.anyio
TOKEN = "test-token-vertex"
REFRESH_TOKEN = "test-refresh-token-vertex"
# The file of `gcloud auth application-default login` (vertex-login), made up for the tests.
ADC = {
    "type": "authorized_user",
    "client_id": "test-client.apps.googleusercontent.com",
    "client_secret": "test-client-secret",
    "refresh_token": REFRESH_TOKEN,
    "universe_domain": "googleapis.com",
}
SCRIPT = Path(__file__).resolve().parents[3] / "ops" / "vertex" / "service_account_key.py"
ANSWER = {
    "id": "msg_test",
    "type": "message",
    "role": "assistant",
    "model": "claude-sonnet-5-5",
    "content": [{"type": "text", "text": "ok"}],
    "stop_reason": "end_turn",
    "stop_sequence": None,
    "usage": {"input_tokens": 10, "output_tokens": 2},
}


@pytest.fixture(scope="module")
def private_key() -> str:
    key = rsa.generate_private_key(public_exponent=65_537, key_size=2_048)
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


def _key(private_key: str, project: str = PROJECT) -> dict[str, str]:
    """A made-up key of a service account; its private key exists only in this test."""
    return {
        "type": "service_account",
        "project_id": project,
        "private_key_id": "test",
        "private_key": private_key,
        "client_email": f"agent-test@{project}.iam.gserviceaccount.com",
        "client_id": "1",
        "token_uri": "https://oauth2.googleapis.com/token",
    }


@pytest.fixture
def settings(tmp_path: Path, private_key: str) -> Settings:
    (tmp_path / vertex.VERTEX_CREDENTIALS_NAME).write_text(json.dumps(_key(private_key)), "utf-8")
    return Settings(
        app_env="test",
        agent_model_mode="live",
        agent_model=SONNET,
        agent_allowed_models=f"{SONNET},{HAIKU_45}",
        agent_daily_cost_limit_usd=Decimal(1),
        vertex_project=PROJECT,
        vertex_secrets_dir=tmp_path,
    )


@pytest.fixture
def tokens(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Google's token endpoint is replaced: each sign-in only gets a fixed token."""
    calls: list[str] = []

    def refresh(credentials: Any, _request: Any) -> None:
        calls.append(type(credentials).__name__)
        credentials.token = TOKEN
        credentials.expiry = datetime.datetime.now(datetime.UTC).replace(
            tzinfo=None
        ) + datetime.timedelta(hours=1)

    monkeypatch.setattr(service_account.Credentials, "refresh", refresh)
    monkeypatch.setattr(user_credentials.Credentials, "refresh", refresh)
    return calls


@pytest.fixture
def adc(settings: Settings) -> Settings:
    """Your Google account instead of a service account, as vertex-login stores it."""
    (settings.vertex_secrets_dir / vertex.VERTEX_CREDENTIALS_NAME).write_text(
        json.dumps(ADC), encoding="utf-8"
    )
    return settings


@pytest.fixture(autouse=True)
def _fresh_federation() -> Iterator[None]:
    vertex._federated_credentials.cache_clear()
    yield
    vertex._federated_credentials.cache_clear()


# ----- IDs, EU rule, settings ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("model_id", "in_eu"),
    [
        (SONNET, True),
        ("vertex:eu:claude-opus-5-5", True),
        ("vertex:eu:claude-haiku-4-5@20251001", True),
        ("vertex:global:claude-sonnet-5-5", False),
        ("vertex:us:claude-sonnet-5-5", False),
        ("vertex:europe-west1:claude-haiku-4-5@20251001", False),
        ("vertex:europe-west3:claude-sonnet-5-5", False),
        ("vertex:EU:claude-sonnet-5-5", False),
        ("vertex:eu:gemini-4-carbon", False),
        ("vertex:eu:", False),
        ("vertex::claude-sonnet-5-5", False),
        ("vertex:eu:claude-sonnet-5-5:extra", False),
        ("vertex:eu:claude-sonnet-5-5@2026", False),
        ("eu.anthropic.claude-haiku-5-5", True),
        ("global.anthropic.claude-haiku-5-5", False),
    ],
)
def test_only_the_location_eu_stays_in_the_eu(model_id: str, in_eu: bool) -> None:
    assert stays_in_the_eu(model_id) is in_eu


@pytest.mark.parametrize(
    "changes",
    [
        {"agent_model": "vertex:global:claude-sonnet-5-5"},
        {"agent_allowed_models": f"{SONNET},vertex:us:claude-sonnet-5-5"},
        {"agent_model_invoice": "vertex:eu:claude-opus-5-5"},
        {"vertex_project": ""},
    ],
)
def test_settings_that_could_leave_the_eu_or_lack_the_project_are_refused(
    settings: Settings, changes: dict[str, str]
) -> None:
    check_model_settings(settings)
    with pytest.raises(AgentConfigurationError) as raised:
        check_model_settings(settings.model_copy(update=changes))
    assert PROJECT not in str(raised.value)


def test_the_old_names_still_count_when_the_new_ones_are_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENT_MODEL_MODE", "bedrock")
    monkeypatch.setenv("AGENT_MODEL", "")
    monkeypatch.setenv("BEDROCK_MODEL", "")
    monkeypatch.setenv("AGENT_MODEL_INVOICE", "")
    monkeypatch.setenv("BEDROCK_MODEL_INVOICE", HAIKU_45)
    monkeypatch.setenv("AGENT_MODEL_TRIAGE", SONNET)
    monkeypatch.setenv("BEDROCK_MODEL_TRIAGE", HAIKU_45)
    monkeypatch.setenv("BEDROCK_ALLOWED_MODELS", HAIKU_45)
    settings = Settings()
    assert settings.agent_model_mode == "live"
    assert settings.agent_model == "eu.anthropic.claude-haiku-5-5"
    assert (settings.agent_model_invoice, settings.agent_model_triage) == (HAIKU_45, SONNET)
    assert settings.agent_allowed_models == HAIKU_45
    assert Settings(bedrock_model=HAIKU_45).agent_model == HAIKU_45
    assert Settings(agent_model=SONNET, bedrock_model=HAIKU_45).agent_model == SONNET


def test_vertex_models_are_selectable_with_a_name(settings: Settings) -> None:
    assert selectable_models(settings) == (HAIKU_45, SONNET)
    assert model_label(SONNET) == "Claude Sonnet 5.5 (Vertex)"


def test_the_benchmark_runs_a_vertex_model_only_with_the_project(settings: Settings) -> None:
    copy = benchmark_settings(settings.model_copy(update={"agent_allowed_models": ""}), SONNET)
    assert {copy.agent_model, copy.agent_model_mail} == {SONNET}
    assert SONNET in copy.agent_allowed_models.split(",")
    with pytest.raises(AgentConfigurationError):
        benchmark_settings(settings.model_copy(update={"vertex_project": ""}), SONNET)


def test_the_estimate_adds_the_surcharge_of_the_multi_region() -> None:
    # Sonnet 5.5 globally: 2 and 10 USD per million tokens (price table of Pydantic AI).
    assert estimate_usd(SONNET, 1_000_000, 1_000_000) == Decimal("13.2")
    assert estimate_usd("vertex:eu:claude-unknown-9", 1_000, 1_000) is None


# ----- one call -------------------------------------------------------------------------------


class Call:
    """Runs the agent once with the real Vertex model; only the network is replaced."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.steps: list[AgentStep] = []
        self.requests: list[httpx2.Request] = []

    async def _record(self, step: AgentStep) -> None:
        self.steps.append(step)

    @asynccontextmanager
    async def _open(self, _settings: Settings) -> AsyncIterator[Any]:
        yield None

    async def run(self, answer: Callable[[httpx2.Request], httpx2.Response]) -> AgentResult:
        model: Any = build_model(self.settings, "support")

        def send(request: httpx2.Request) -> httpx2.Response:
            self.requests.append(request)
            return answer(request)

        model.wrapped.client._client = httpx2.AsyncClient(transport=httpx2.MockTransport(send))

        def given(_settings: Settings, _task: AgentTask) -> Any:
            return model

        async def spent_today() -> DayCosts:
            # Nothing spent yet: the daily limit applies to Vertex as to Bedrock.
            return DayCosts(
                priced_usd=Decimal(0),
                unpriced_input_tokens=0,
                unpriced_output_tokens=0,
                unmeasured_calls=0,
            )

        client = PydanticModelClient(self.settings, given, self._open, spent_today=spent_today)
        with models.override_allow_model_requests(True):
            return await client.run(
                "support", "Wie lange dauert die Lieferung?", self._record, AgentAccess()
            )


async def test_a_call_goes_to_the_eu_endpoint_with_limits_and_costs_with_surcharge(
    settings: Settings, tokens: list[str]
) -> None:
    call = Call(settings)
    result = await call.run(lambda _request: httpx2.Response(200, json=ANSWER))
    assert (result.outcome, result.text) == ("answer", "ok")
    (request,) = call.requests
    assert request.url.host == "aiplatform.eu.rep.googleapis.com"
    assert request.url.path == (
        f"/v1/projects/{PROJECT}/locations/eu/publishers/anthropic/models/"
        "claude-sonnet-5-5:rawPredict"
    )
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    body = json.loads(request.content)
    assert body["max_tokens"] == 2_000
    # thinking=False: Sonnet 5.5 refuses "disabled" and thinks nothing before answering with
    # "between_tools" (Pydantic AI, profiles/anthropic.py).
    assert body["thinking"] == {"type": "between_tools"}
    assert "cache_control" not in request.content.decode()
    assert tokens == ["Credentials"]
    (step,) = call.steps
    assert (step.model, step.code, step.input_tokens, step.output_tokens) == (SONNET, "ok", 10, 2)
    # 10 x 2 + 2 x 10 USD per million tokens, plus 10 %.
    assert step.cost_usd == Decimal("0.000044")


def _refuse(status: int) -> Callable[[httpx2.Request], httpx2.Response]:
    error = {"type": "error", "error": {"type": "api_error", "message": "test"}}
    return lambda _request: httpx2.Response(status, json=error)


def _no_connection(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ConnectError("test", request=request)


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (_refuse(401), "model_authentication"),
        (_refuse(403), "model_authentication"),
        (_refuse(404), "model_not_found"),
        (_refuse(429), "model_rate_limit"),
        (_refuse(500), "model_api_error"),
        (_refuse(529), "model_api_error"),
        (_no_connection, "model_not_reachable"),
    ],
)
async def test_errors_are_sent_once_and_go_to_a_person(
    settings: Settings,
    tokens: list[str],
    answer: Callable[[httpx2.Request], httpx2.Response],
    code: str,
) -> None:
    call = Call(settings)
    result = await call.run(answer)
    assert (result.outcome, result.code) == ("needs_human", code)
    assert len(call.requests) == 1
    (step,) = call.steps
    assert (step.model, step.code, step.cost_usd) == (SONNET, code, None)
    assert tokens == ["Credentials"]


# ----- sign-in --------------------------------------------------------------------------------


async def test_your_google_account_signs_in_with_application_default_credentials(
    adc: Settings, tokens: list[str]
) -> None:
    """The file of vertex-login: the token of your account goes to the EU endpoint."""
    call = Call(adc)
    result = await call.run(lambda _request: httpx2.Response(200, json=ANSWER))
    assert result.outcome == "answer"
    (request,) = call.requests
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert request.url.host == "aiplatform.eu.rep.googleapis.com"
    assert f"/projects/{PROJECT}/" in request.url.path
    assert tokens == ["Credentials"]
    assert isinstance(vertex.vertex_credentials(adc), user_credentials.Credentials)
    assert vertex.key_project(adc) is None


def test_vertex_check_names_your_account_only_as_a_kind(adc: Settings, tokens: list[str]) -> None:
    code, output = _check(adc)
    assert code == 0
    assert "sign-in: Google account (Application Default Credentials)\n" in output
    assert "key:" not in output
    for secret in (TOKEN, REFRESH_TOKEN, "test-client-secret"):
        assert secret not in output
    assert tokens == ["Credentials"]


_RUNS_A_PROGRAM = {
    "type": "external_account",
    "audience": "secret-value",
    "credential_source": {"executable": {"command": "/bin/secret-value"}},
}


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (None, "no Vertex credentials"),
        ("not json", "not JSON"),
        (json.dumps(_RUNS_A_PROGRAM), "not those of"),
        (json.dumps({"type": "impersonated_service_account", "x": "secret-value"}), "not those"),
        (json.dumps({"type": "authorized_user", "refresh_token": "secret-value"}), "cannot be"),
    ],
)
def test_without_usable_credentials_there_is_no_model(
    settings: Settings, content: str | None, message: str
) -> None:
    key = settings.vertex_secrets_dir / vertex.VERTEX_CREDENTIALS_NAME
    if content is None:
        key.unlink()
    else:
        key.write_text(content, encoding="utf-8")
    with pytest.raises(AgentConfigurationError, match=message) as raised:
        build_model(settings, "support")
    assert "secret-value" not in str(raised.value)


def test_the_server_signs_in_with_its_certificate_once_per_process(
    settings: Settings, tmp_path: Path
) -> None:
    """The configuration of `aws-identity configure-google`: an exchange over mTLS, no key."""
    config = {
        "type": "external_account",
        "audience": "//iam.googleapis.com/projects/123456/locations/global/"
        "workloadIdentityPools/test-pool/providers/test-provider",
        "subject_token_type": "urn:ietf:params:oauth:token-type:mtls",
        "token_url": "https://sts.mtls.googleapis.com/v1/token",
        "credential_source": {
            "certificate": {"certificate_config_location": str(tmp_path / "certificate.json")}
        },
    }
    (tmp_path / vertex.VERTEX_CREDENTIAL_CONFIG).write_text(json.dumps(config), "utf-8")
    server = settings.model_copy(update={"vertex_auth": "workload_identity"})
    first = vertex.vertex_credentials(server)
    assert type(first).__module__ == "google.auth.identity_pool"
    assert first._mtls_required()
    assert vertex.vertex_credentials(server) is first
    assert vertex.key_project(server) is None


def test_without_the_configuration_the_server_has_no_model(settings: Settings) -> None:
    server = settings.model_copy(update={"vertex_auth": "workload_identity"})
    with pytest.raises(AgentConfigurationError, match="no Google configuration"):
        build_model(server, "support")


# ----- vertex-check ----------------------------------------------------------------------------


def _check(settings: Settings) -> tuple[int, str]:
    lines: list[str] = []
    code = vertex_check(settings, lines.append)
    return code, "".join(lines)


def test_vertex_check_signs_in_and_names_the_models_without_secrets(
    settings: Settings, tokens: list[str], private_key: str
) -> None:
    code, output = _check(settings.model_copy(update={"agent_model_invoice": HAIKU_45}))
    assert code == 0
    assert f"project: {PROJECT}\n" in output
    assert (
        f"model: {SONNET} (location: eu, tasks: support, triage, phone, mail, allowed: yes)\n"
        in output
    )
    assert "sign-in: service account\n" in output
    assert "token: ok\n" in output
    assert TOKEN not in output
    assert "PRIVATE KEY" not in output
    assert private_key[40:80] not in output
    assert tokens == ["Credentials"]


@pytest.mark.usefixtures("tokens")
def test_vertex_check_stops_on_a_key_of_another_project(
    settings: Settings, private_key: str
) -> None:
    key = settings.vertex_secrets_dir / vertex.VERTEX_CREDENTIALS_NAME
    key.write_text(json.dumps(_key(private_key, "anderes-projekt")), encoding="utf-8")
    code, output = _check(settings)
    assert code == 1
    assert "key: belongs to another project than VERTEX_PROJECT\n" in output
    assert "anderes-projekt" not in output


def test_vertex_check_stops_when_google_refuses_the_sign_in(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_credentials: Any, _request: Any) -> None:
        # google-auth has no type hints for its exceptions.
        raise RefreshError(  # type: ignore[no-untyped-call]
            "invalid_grant: account agent-test@vertex-testprojekt"
        )

    monkeypatch.setattr(service_account.Credentials, "refresh", refuse)
    code, output = _check(settings)
    assert code == 1
    assert "token: RefreshError\n" in output
    assert "agent-test" not in output
    assert output.endswith("result: STOP, see docs/VERTEX.md\n")


# ----- vertex-key -------------------------------------------------------------------------------


def _load_tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("vertex_key_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.mark.skipif(os.geteuid() != 0, reason="chown needs root (dev container)")
def test_the_key_is_stored_for_the_api_user_only_and_never_printed(
    tmp_path: Path, private_key: str, capfd: pytest.CaptureFixture[str]
) -> None:
    tool, target = _load_tool(), tmp_path / "service_account.json"
    key = _key(private_key)
    assert tool.main(["set"], target, io.StringIO(json.dumps(key))) == 0
    assert json.loads(target.read_text(encoding="utf-8")) == key
    info = target.stat()
    assert (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) == (10001, 10001, 0o400)
    assert list(tmp_path.iterdir()) == [target]
    output = capfd.readouterr()
    assert output.out == f"Vertex key stored (project {PROJECT})\n"
    assert private_key[40:80] not in output.out + output.err

    assert tool.main(["delete"], target) == 0
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "text",
    [
        "",
        "kein json secret-value",
        json.dumps({"type": "authorized_user", "refresh_token": "secret-value"}),
        json.dumps({"type": "service_account", "private_key": "secret-value"}),
        json.dumps(["secret-value"]),
        "x" * 20_001,
    ],
)
def test_anything_but_a_key_of_a_service_account_is_not_stored(
    tmp_path: Path, text: str, capfd: pytest.CaptureFixture[str]
) -> None:
    tool, target = _load_tool(), tmp_path / "service_account.json"
    assert tool.main(["set"], target, io.StringIO(text)) == 2
    assert not target.exists()
    output = capfd.readouterr()
    assert "secret-value" not in output.out + output.err


def test_a_key_is_not_typed_in_on_a_terminal(tmp_path: Path, private_key: str) -> None:
    tool, target = _load_tool(), tmp_path / "service_account.json"
    assert tool.main(["set"], target, Terminal(json.dumps(_key(private_key)))) == 2
    assert not target.exists()
