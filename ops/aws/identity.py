"""The server's identity for AWS IAM Roles Anywhere (decision 0045) and Google Workload Identity
Federation (decision 0062), for people only.

docker compose run --rm aws-identity <command>

- init --name <name>: a new CA (10 years) and a certificate for the server (1 year). Prints the
  CA certificate for the trust anchor; it is public. The CA's key stays in its own volume, which
  only this tool mounts.
- renew: a new key and certificate for the server from the same CA; then restart api.
- configure --trust-anchor-arn ... --profile-arn ... --role-arn ...: the AWS profile "bedrock"
  that boto3 reads; aws_signing_helper turns the certificate into short-lived credentials.
- configure-google --provider projects/<number>/locations/global/workloadIdentityPools/<pool>/
  providers/<provider> [--service-account <email>]: the configuration with which google-auth
  turns the same certificate into short-lived tokens for Vertex AI. A renewal serves both.
- status: what exists and when the certificates expire. Never prints a key.
- delete: removes everything, the CA included.

Runs as root in its own container without network. api mounts only the server's folder, read-only.
"""

import argparse
import datetime
import json
import os
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

APP_UID = 10001  # user "app" in backend/Dockerfile
CA_DIR = Path("/run/aws-ca")
SERVER_DIR = Path("/run/aws-secrets")
VERTEX_DIR = Path("/run/vertex-secrets")
HELPER = "/usr/local/bin/aws_signing_helper"
PROFILE = "bedrock"
CA_DAYS = 3650
SERVER_DAYS = 365

# AWS regions in EU member states, as in app/agent/cli.py.
_EU = r"eu-(?:central-1|north-1|south-1|south-2|west-1|west-3)"
_ARNS = {
    "trust_anchor_arn": re.compile(
        rf"arn:aws:rolesanywhere:{_EU}:\d{{12}}:trust-anchor/[0-9a-f-]{{36}}"
    ),
    "profile_arn": re.compile(rf"arn:aws:rolesanywhere:{_EU}:\d{{12}}:profile/[0-9a-f-]{{36}}"),
    "role_arn": re.compile(r"arn:aws:iam::\d{12}:role/[\w+=,.@/-]{1,512}"),
}
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
# The pool provider by project number, and a service account to impersonate (decision 0062).
_GOOGLE_PROVIDER = re.compile(
    r"projects/\d{6,20}/locations/global/workloadIdentityPools/[a-z0-9-]{4,32}"
    r"/providers/[a-z0-9-]{4,32}"
)
_SERVICE_ACCOUNT = re.compile(
    r"[a-z][a-z0-9-]{4,28}[a-z0-9]@[a-z][a-z0-9-]{4,28}[a-z0-9]\.iam\.gserviceaccount\.com"
)
# Files of google-auth (decision 0062); they hold no key, only paths and names.
GOOGLE_CREDENTIALS = "credential_config.json"
GOOGLE_CERTIFICATE = "certificate_config.json"


def _write(path: Path, data: bytes, mode: int, owner: int = 0) -> None:
    """Replace the file in one step, with its mode from the start."""
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.unlink(missing_ok=True)
    descriptor = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(descriptor, "wb") as file:
        file.write(data)
    os.chown(tmp, owner, owner)
    tmp.replace(path)


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def _key_pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def _cert_pem(cert: x509.Certificate) -> bytes:
    return cert.public_bytes(serialization.Encoding.PEM)


def _new_ca(name: str, ca_dir: Path) -> x509.Certificate:
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{name} CA")])
    now = _now()
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=CA_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    ca_dir.mkdir(parents=True, exist_ok=True)
    _write(ca_dir / "ca-key.pem", _key_pem(key), 0o400)
    _write(ca_dir / "ca-certificate.pem", _cert_pem(cert), 0o444)
    return cert


def _issue(ca_dir: Path, server_dir: Path) -> x509.Certificate:
    """A key and certificate for the server, signed by the CA; the server's name from the CA."""
    ca_key = serialization.load_pem_private_key((ca_dir / "ca-key.pem").read_bytes(), None)
    if not isinstance(ca_key, ec.EllipticCurvePrivateKey):
        msg = "unexpected CA key"
        raise TypeError(msg)
    ca_cert = x509.load_pem_x509_certificate((ca_dir / "ca-certificate.pem").read_bytes())
    ca_name = ca_cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value
    name = str(ca_name).removesuffix(" CA")
    key = ec.generate_private_key(ec.SECP256R1())
    now = _now()
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=SERVER_DAYS))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )
    server_dir.mkdir(parents=True, exist_ok=True)
    # Only api reads the key.
    _write(server_dir / "private-key.pem", _key_pem(key), 0o400, APP_UID)
    _write(server_dir / "certificate.pem", _cert_pem(cert), 0o444)
    return cert


def _expiry(path: Path) -> str:
    if not path.exists():
        return "missing"
    cert = x509.load_pem_x509_certificate(path.read_bytes())
    return f"valid until {cert.not_valid_after_utc.isoformat(timespec='minutes')}"


def init(name: str, ca_dir: Path, server_dir: Path, *, force: bool) -> int:
    if not _NAME.fullmatch(name):
        sys.stderr.write("name: lower-case letters, digits and hyphens, up to 63 characters\n")
        return 2
    if (ca_dir / "ca-key.pem").exists() and not force:
        sys.stderr.write("a CA exists already; renew, or init --force for a new trust anchor\n")
        return 2
    ca = _new_ca(name, ca_dir)
    cert = _issue(ca_dir, server_dir)
    sys.stdout.write(
        f"server certificate for CN={name}, valid until"
        f" {cert.not_valid_after_utc.isoformat(timespec='minutes')}\n"
        "CA certificate for the trust anchor (public):\n"
    )
    sys.stdout.write(_cert_pem(ca).decode())
    return 0


def renew(ca_dir: Path, server_dir: Path) -> int:
    if not (ca_dir / "ca-key.pem").exists():
        sys.stderr.write("no CA: run init first\n")
        return 2
    cert = _issue(ca_dir, server_dir)
    sys.stdout.write(
        f"new server certificate, valid until"
        f" {cert.not_valid_after_utc.isoformat(timespec='minutes')}; restart api\n"
    )
    return 0


def configure(arns: dict[str, str], server_dir: Path) -> int:
    for field, pattern in _ARNS.items():
        if not pattern.fullmatch(arns[field]):
            sys.stderr.write(
                f"{field.replace('_', '-')}: not an ARN of this kind in an EU region\n"
            )
            return 2
    process = " ".join(
        [
            HELPER,
            "credential-process",
            f"--certificate {server_dir / 'certificate.pem'}",
            f"--private-key {server_dir / 'private-key.pem'}",
            f"--trust-anchor-arn {arns['trust_anchor_arn']}",
            f"--profile-arn {arns['profile_arn']}",
            f"--role-arn {arns['role_arn']}",
        ]
    )
    server_dir.mkdir(parents=True, exist_ok=True)
    _write(
        server_dir / "config",
        f"[profile {PROFILE}]\ncredential_process = {process}\n".encode(),
        0o444,
    )
    sys.stdout.write(f"AWS profile {PROFILE} written; restart api\n")
    return 0


def configure_google(
    provider: str, service_account: str | None, server_dir: Path, vertex_dir: Path
) -> int:
    """Writes what google-auth needs to exchange the server's certificate over mTLS for a token
    (Workload Identity Federation with X.509)."""
    if not _GOOGLE_PROVIDER.fullmatch(provider):
        sys.stderr.write(
            "provider: projects/<number>/locations/global/workloadIdentityPools/<pool>"
            "/providers/<provider>\n"
        )
        return 2
    if service_account is not None and not _SERVICE_ACCOUNT.fullmatch(service_account):
        sys.stderr.write("service-account: the address of a service account of a project\n")
        return 2
    certificate = {
        "cert_configs": {
            "workload": {
                "cert_path": str(server_dir / "certificate.pem"),
                "key_path": str(server_dir / "private-key.pem"),
            }
        }
    }
    credentials: dict[str, object] = {
        "universe_domain": "googleapis.com",
        "type": "external_account",
        "audience": f"//iam.googleapis.com/{provider}",
        "subject_token_type": "urn:ietf:params:oauth:token-type:mtls",
        "token_url": "https://sts.mtls.googleapis.com/v1/token",
        "credential_source": {
            "certificate": {"certificate_config_location": str(vertex_dir / GOOGLE_CERTIFICATE)}
        },
    }
    if service_account is not None:
        credentials["service_account_impersonation_url"] = (
            "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/"
            f"{service_account}:generateAccessToken"
        )
    vertex_dir.mkdir(parents=True, exist_ok=True)
    _write(vertex_dir / GOOGLE_CERTIFICATE, json.dumps(certificate, indent=2).encode(), 0o444)
    _write(vertex_dir / GOOGLE_CREDENTIALS, json.dumps(credentials, indent=2).encode(), 0o444)
    sys.stdout.write("Google configuration written; restart api (VERTEX_AUTH=workload_identity)\n")
    return 0


def status(ca_dir: Path, server_dir: Path, vertex_dir: Path = VERTEX_DIR) -> int:
    sys.stdout.write(f"CA: {_expiry(ca_dir / 'ca-certificate.pem')}\n")
    sys.stdout.write(f"server certificate: {_expiry(server_dir / 'certificate.pem')}\n")
    configured = "written" if (server_dir / "config").exists() else "missing"
    sys.stdout.write(f"AWS profile {PROFILE}: {configured}\n")
    google = "written" if (vertex_dir / GOOGLE_CREDENTIALS).exists() else "missing"
    sys.stdout.write(f"Google configuration: {google}\n")
    return 0


def delete(ca_dir: Path, server_dir: Path, vertex_dir: Path = VERTEX_DIR) -> int:
    for folder in (ca_dir, server_dir):
        for name in (
            "ca-key.pem",
            "ca-certificate.pem",
            "private-key.pem",
            "certificate.pem",
            "config",
        ):
            (folder / name).unlink(missing_ok=True)
    for name in (GOOGLE_CREDENTIALS, GOOGLE_CERTIFICATE):
        (vertex_dir / name).unlink(missing_ok=True)
    sys.stdout.write("CA, server certificate, AWS profile and Google configuration deleted\n")
    return 0


def main(
    argv: Sequence[str] | None = None,
    ca_dir: Path = CA_DIR,
    server_dir: Path = SERVER_DIR,
    vertex_dir: Path = VERTEX_DIR,
) -> int:
    parser = argparse.ArgumentParser(prog="aws-identity")
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("init")
    start.add_argument("--name", required=True)
    start.add_argument("--force", action="store_true")
    sub.add_parser("renew")
    setup = sub.add_parser("configure")
    setup.add_argument("--trust-anchor-arn", required=True)
    setup.add_argument("--profile-arn", required=True)
    setup.add_argument("--role-arn", required=True)
    google = sub.add_parser("configure-google")
    google.add_argument("--provider", required=True)
    google.add_argument("--service-account")
    sub.add_parser("status")
    sub.add_parser("delete")
    args = parser.parse_args(argv)
    match args.command:
        case "init":
            return init(args.name, ca_dir, server_dir, force=args.force)
        case "renew":
            return renew(ca_dir, server_dir)
        case "configure":
            arns = {field: getattr(args, field) for field in _ARNS}
            return configure(arns, server_dir)
        case "configure-google":
            return configure_google(args.provider, args.service_account, server_dir, vertex_dir)
        case "status":
            return status(ca_dir, server_dir, vertex_dir)
        case _:
            return delete(ca_dir, server_dir, vertex_dir)


if __name__ == "__main__":
    sys.exit(main())
