"""The server's identity for IAM Roles Anywhere and Google Workload Identity Federation
(ops/aws/identity.py): CA, certificate, AWS profile, Google configuration."""

import datetime
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path
from types import ModuleType

import pytest
from cryptography import x509
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

SCRIPT = Path(__file__).resolve().parents[3] / "ops" / "aws" / "identity.py"
ACCOUNT = "123456789012"
UUID = "0f3a4b5c-6d7e-4f80-9a1b-2c3d4e5f6a7b"
ARNS = [
    "--trust-anchor-arn",
    f"arn:aws:rolesanywhere:eu-central-1:{ACCOUNT}:trust-anchor/{UUID}",
    "--profile-arn",
    f"arn:aws:rolesanywhere:eu-central-1:{ACCOUNT}:profile/{UUID}",
    "--role-arn",
    f"arn:aws:iam::{ACCOUNT}:role/business-agent-bedrock",
]

PROVIDER = "projects/123456789/locations/global/workloadIdentityPools/bwl-pool/providers/bwl-x509"
SERVICE_ACCOUNT = "business-agent@vertex-testprojekt.iam.gserviceaccount.com"

pytestmark = pytest.mark.skipif(os.geteuid() != 0, reason="chown needs root (dev container)")


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("aws_identity", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["aws_identity"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def identity() -> ModuleType:
    return _load()


def _run(identity: ModuleType, tmp_path: Path, *argv: str) -> int:
    code: int = identity.main(list(argv), tmp_path / "ca", tmp_path / "server", tmp_path / "vertex")
    return code


def _certificate(path: Path) -> x509.Certificate:
    return x509.load_pem_x509_certificate(path.read_bytes())


def test_init_makes_a_ca_and_a_server_certificate_it_signed(
    identity: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(identity, tmp_path, "init", "--name", "bwl-server") == 0

    ca = _certificate(tmp_path / "ca" / "ca-certificate.pem")
    server = _certificate(tmp_path / "server" / "certificate.pem")
    server.verify_directly_issued_by(ca)
    assert server.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == "bwl-server"
    assert ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    assert not server.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    usage = server.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert list(usage) == [ExtendedKeyUsageOID.CLIENT_AUTH]
    days = (server.not_valid_after_utc - datetime.datetime.now(datetime.UTC)).days
    assert 363 <= days <= 365

    # Only api reads the server's key; the CA's key only root, in its own folder.
    key = (tmp_path / "server" / "private-key.pem").stat()
    assert (key.st_uid, stat.S_IMODE(key.st_mode)) == (10001, 0o400)
    ca_key = (tmp_path / "ca" / "ca-key.pem").stat()
    assert (ca_key.st_uid, stat.S_IMODE(ca_key.st_mode)) == (0, 0o400)
    # The CA certificate is printed for the trust anchor, no key ever.
    out = capsys.readouterr().out
    assert "BEGIN CERTIFICATE" in out
    assert "PRIVATE KEY" not in out


def test_a_second_init_needs_force(identity: ModuleType, tmp_path: Path) -> None:
    assert _run(identity, tmp_path, "init", "--name", "bwl-server") == 0
    first = (tmp_path / "ca" / "ca-key.pem").read_bytes()
    assert _run(identity, tmp_path, "init", "--name", "bwl-server") == 2
    assert (tmp_path / "ca" / "ca-key.pem").read_bytes() == first
    assert _run(identity, tmp_path, "init", "--name", "bwl-server", "--force") == 0
    assert (tmp_path / "ca" / "ca-key.pem").read_bytes() != first


@pytest.mark.parametrize("name", ["Server", "bwl_server", "-bwl", ""])
def test_names_are_plain(identity: ModuleType, tmp_path: Path, name: str) -> None:
    assert _run(identity, tmp_path, "init", f"--name={name}") == 2
    assert not (tmp_path / "ca").exists()


def test_renew_makes_a_new_key_from_the_same_ca(identity: ModuleType, tmp_path: Path) -> None:
    assert _run(identity, tmp_path, "renew") == 2
    assert _run(identity, tmp_path, "init", "--name", "bwl-server") == 0
    old_key = (tmp_path / "server" / "private-key.pem").read_bytes()
    assert _run(identity, tmp_path, "renew") == 0
    assert (tmp_path / "server" / "private-key.pem").read_bytes() != old_key
    ca = _certificate(tmp_path / "ca" / "ca-certificate.pem")
    _certificate(tmp_path / "server" / "certificate.pem").verify_directly_issued_by(ca)


def test_configure_writes_the_profile_for_the_signing_helper(
    identity: ModuleType, tmp_path: Path
) -> None:
    assert _run(identity, tmp_path, "configure", *ARNS) == 0
    config = (tmp_path / "server" / "config").read_text(encoding="utf-8")
    assert config.startswith("[profile bedrock]\ncredential_process = ")
    assert "/usr/local/bin/aws_signing_helper credential-process" in config
    assert f"--certificate {tmp_path / 'server' / 'certificate.pem'}" in config
    assert f"--role-arn arn:aws:iam::{ACCOUNT}:role/business-agent-bedrock" in config


@pytest.mark.parametrize(
    ("position", "value"),
    [
        (1, f"arn:aws:rolesanywhere:us-east-1:{ACCOUNT}:trust-anchor/{UUID}"),
        (1, f"arn:aws:rolesanywhere:eu-central-2:{ACCOUNT}:trust-anchor/{UUID}"),
        (3, f"arn:aws:rolesanywhere:eu-central-1:{ACCOUNT}:trust-anchor/{UUID}"),
        (5, f"arn:aws:iam::{ACCOUNT}:user/someone"),
        (5, f"arn:aws:iam::{ACCOUNT}:role/x --role-arn other"),
    ],
)
def test_configure_accepts_only_eu_arns_of_the_right_kind(
    identity: ModuleType, tmp_path: Path, position: int, value: str
) -> None:
    arns = list(ARNS)
    arns[position] = value
    assert _run(identity, tmp_path, "configure", *arns) == 2
    assert not (tmp_path / "server" / "config").exists()


def test_status_and_delete(
    identity: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(identity, tmp_path, "init", "--name", "bwl-server") == 0
    assert _run(identity, tmp_path, "configure", *ARNS) == 0
    capsys.readouterr()
    assert _run(identity, tmp_path, "status") == 0
    out = capsys.readouterr().out
    assert "server certificate: valid until" in out
    assert "AWS profile bedrock: written" in out
    assert "Google configuration: missing" in out
    assert "PRIVATE KEY" not in out
    assert _run(identity, tmp_path, "configure-google", "--provider", PROVIDER) == 0
    capsys.readouterr()
    assert _run(identity, tmp_path, "status") == 0
    assert "Google configuration: written" in capsys.readouterr().out

    assert _run(identity, tmp_path, "delete") == 0
    assert list((tmp_path / "ca").iterdir()) == []
    assert list((tmp_path / "server").iterdir()) == []
    assert list((tmp_path / "vertex").iterdir()) == []


def test_configure_google_points_google_auth_to_the_server_certificate(
    identity: ModuleType, tmp_path: Path
) -> None:
    """The files google-auth reads for Workload Identity Federation with X.509 (decision 0062)."""
    assert _run(identity, tmp_path, "init", "--name", "bwl-server") == 0
    assert _run(identity, tmp_path, "configure-google", "--provider", PROVIDER) == 0
    vertex = tmp_path / "vertex"
    certificate = json.loads((vertex / "certificate_config.json").read_text(encoding="utf-8"))
    assert certificate == {
        "cert_configs": {
            "workload": {
                "cert_path": str(tmp_path / "server" / "certificate.pem"),
                "key_path": str(tmp_path / "server" / "private-key.pem"),
            }
        }
    }
    config = json.loads((vertex / "credential_config.json").read_text(encoding="utf-8"))
    assert config["type"] == "external_account"
    assert config["audience"] == f"//iam.googleapis.com/{PROVIDER}"
    assert config["subject_token_type"] == "urn:ietf:params:oauth:token-type:mtls"
    assert config["token_url"] == "https://sts.mtls.googleapis.com/v1/token"
    assert config["credential_source"] == {
        "certificate": {"certificate_config_location": str(vertex / "certificate_config.json")}
    }
    assert "service_account_impersonation_url" not in config
    for name in ("certificate_config.json", "credential_config.json"):
        assert stat.S_IMODE((vertex / name).stat().st_mode) == 0o444
        assert "PRIVATE KEY" not in (vertex / name).read_text(encoding="utf-8")

    args = ("configure-google", "--provider", PROVIDER, "--service-account", SERVICE_ACCOUNT)
    assert _run(identity, tmp_path, *args) == 0
    config = json.loads((vertex / "credential_config.json").read_text(encoding="utf-8"))
    assert config["service_account_impersonation_url"] == (
        "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/"
        f"{SERVICE_ACCOUNT}:generateAccessToken"
    )


@pytest.mark.parametrize(
    "args",
    [
        ("--provider", "projects/my-project/locations/global/workloadIdentityPools/p/providers/x"),
        ("--provider", PROVIDER.replace("global", "europe-west3")),
        ("--provider", PROVIDER + " --other"),
        ("--provider", PROVIDER, "--service-account", "someone@gmail.com"),
    ],
)
def test_configure_google_accepts_only_a_pool_provider_and_a_service_account(
    identity: ModuleType, tmp_path: Path, args: tuple[str, ...]
) -> None:
    assert _run(identity, tmp_path, "configure-google", *args) == 2
    assert not (tmp_path / "vertex").exists()
