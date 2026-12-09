"""Templates of the systems an admin may connect on the page Pipelines (decision 0053).

A template is the repo's pipeline of a system (`pipelines/<system>/workflows`, or `templates` for
systems that are only connected here, such as Zammad) with IDs of its own:
the credential and the workflows get IDs that start with `Conn`. The import at every start
(`ops/n8n/import.sh`) only touches the repo's IDs, and the helper service n8n-connect only writes
`Conn` IDs. The webhook paths stay the same, so the connector calls the system as before.
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal
from urllib.parse import urlsplit

from app.connectors.systems import SourceSystem

# The webhook credential that n8n-import keeps up to date; every pipeline's webhook uses it.
PIPELINE_TOKEN_ID: Final = "PipelineToken001"  # noqa: S105 (an ID, not a secret)
_OWN_ID: Final = re.compile(r"^Conn[A-Za-z0-9]{12}$")
_MAX_VALUE: Final = 512
# Control characters have no place in an address, a user name or a token.
_FIRST_PRINTABLE: Final = 32


# The kind of system a template connects (decision 0055); it decides what the connection test reads.
TemplateKind = Literal["ticket", "crm", "erp", "accounting", "mail"]
# In the Gmail workflows: the time of connecting in seconds; older mails are never read (0060).
CONNECTED_AFTER: Final = "__CONNECTED_AFTER__"
# Google's Gmail API, and the mock's for the tests: n8n-connect then signs in at the mock with a
# fixed test client instead of the one from google-key (decision 0060).
GMAIL_SITE: Final = "https://gmail.googleapis.com"
GMAIL_MOCK_SITE: Final = "http://mocks:8100/gmail"
# In the IMAP workflows: the folder of invoices, MAILBOX_INVOICE_LABEL (decision 0061).
INVOICE_FOLDER: Final = "__INVOICE_FOLDER__"
# The mail adapter that speaks IMAP and SMTP for n8n (decision 0061); a site is one of its
# providers. GreenMail only in the tests: mail-bridge knows it only there.
MAIL_BRIDGE: Final = "http://mail-bridge:8300"
IMAP_PROVIDERS: Final = (
    ("gmx", "GMX"),
    ("webde", "WEB.DE"),
    ("ionos", "IONOS"),
    ("strato", "STRATO"),
)


class InvalidConnectionError(ValueError):
    """A value of the form does not fit the template. The message names the field, no value."""


@dataclass(frozen=True, slots=True, kw_only=True)
class TemplateField:
    name: str
    label: str
    secret: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class Template:
    system: SourceSystem
    label: str
    site_label: str
    site_hint: str
    site_pattern: re.Pattern[str]
    fields: tuple[TemplateField, ...]
    credential_type: str
    credential_id: str
    credential_name: str
    # The credential the repo's workflows refer to; replaced by `credential_id`.
    repo_credential_id: str
    # File in pipelines/<system>/workflows and the own ID of the workflow made from it.
    workflows: tuple[tuple[str, str], ...]
    placeholder: str
    # What the read test asks for, a ticket or another object of the kind: "not found" proves the
    # system answered.
    test_id: str
    # The folder below pipelines/<system>: `templates` is never imported at the start.
    folder: str = "workflows"
    kind: TemplateKind = "ticket"
    # For `httpHeaderAuth`: the value of the Authorization header, with the fields in braces.
    header_value: str = ""
    # Signed in through the provider instead of a form (Gmail, decision 0060): n8n-connect
    # creates the credential with the token; the app sends only the code of the sign-in.
    oauth: bool = False
    # The sites to choose from instead of typing one, as (site, label) (IMAP, decision 0061).
    site_options: tuple[tuple[str, str], ...] = ()

    def workflow_ids(self) -> list[str]:
        return [own for _, own in self.workflows]

    def check_site(self, site: str) -> str:
        site = site.strip()
        if not self.site_pattern.fullmatch(site):
            raise InvalidConnectionError(f"{self.site_label}: {self.site_hint}")
        return site

    def check_values(self, values: dict[str, str]) -> dict[str, str]:
        checked: dict[str, str] = {}
        for field in self.fields:
            value = values.get(field.name, "")
            value = value if field.secret else value.strip()
            if (
                not value
                or len(value) > _MAX_VALUE
                or any(ord(c) < _FIRST_PRINTABLE for c in value)
            ):
                raise InvalidConnectionError(f"{field.label}: fehlt oder ist ungültig")
            checked[field.name] = value
        return checked

    def credential(self, site: str, values: dict[str, str]) -> dict[str, Any]:
        """The credential for n8n, with the secret values: never stored or logged by the app."""
        host = urlsplit(site).hostname or ""
        match self.credential_type:
            case "jiraSoftwareCloudApi":
                data: dict[str, Any] = {
                    "email": values["email"],
                    "apiToken": values["api_token"],
                    "domain": site,
                }
            case "httpHeaderAuth":
                # The header as the system's documentation names it; empty when disconnecting.
                value = self.header_value.format_map(values) if all(values.values()) else ""
                data = {"name": "Authorization", "value": value}
            case "gmailOAuth2":
                # Without client and token, for disconnecting; n8n-connect makes the real one.
                data = {}
            case "httpBasicAuth":
                # The mailbox's address and password, sent only to mail-bridge (decision 0061).
                data = {"user": values["user"], "password": values["password"]}
            case _:
                msg = f"unknown credential type {self.credential_type}"
                raise ValueError(msg)
        # As for the credentials of ops/n8n/import.sh: requests only to the system's host.
        data |= {"allowedHttpRequestDomains": "domains", "allowedDomains": host}
        return {
            "id": self.credential_id,
            "name": self.credential_name,
            "type": self.credential_type,
            "data": data,
        }

    def cleared_credential(self) -> dict[str, Any]:
        """The same credential without its secret values and pointing nowhere, for disconnecting."""
        return self.credential(self.placeholder, {field.name: "" for field in self.fields})

    def render(
        self, site: str, pipelines_dir: Path, extra: Mapping[str, str] | None = None
    ) -> list[dict[str, Any]]:
        """The repo's workflows with the site, the own IDs and the own credential. `extra`
        replaces further placeholders, such as the time of a Gmail connection."""
        folder = pipelines_dir / self.system / self.folder
        rendered = []
        for file, own_id in self.workflows:
            text = (folder / file).read_text(encoding="utf-8").replace(self.placeholder, site)
            for placeholder, value in (extra or {}).items():
                text = text.replace(placeholder, value)
            workflow = json.loads(text)
            workflow["id"] = own_id
            workflow["name"] = f"{workflow['name']} (angeschlossen)"
            workflow["active"] = False
            for node in workflow["nodes"]:
                if "webhookId" in node:
                    node["webhookId"] = f"conn-{node['webhookId']}"
                for kind, reference in node.get("credentials", {}).items():
                    if reference["id"] == self.repo_credential_id:
                        node["credentials"][kind] = {
                            "id": self.credential_id,
                            "name": self.credential_name,
                        }
                    elif reference["id"] != PIPELINE_TOKEN_ID:
                        msg = f"{file}: unexpected credential {reference['id']}"
                        raise ValueError(msg)
            rendered.append(workflow)
        return rendered


def _template(**kwargs: Any) -> Template:
    template = Template(**kwargs)
    ids = [template.credential_id, *template.workflow_ids()]
    if not all(_OWN_ID.fullmatch(own) for own in ids):
        msg = f"{template.system}: own IDs must match {_OWN_ID.pattern}"
        raise ValueError(msg)
    return template


TEMPLATES: Final[dict[str, Template]] = {
    "jira": _template(
        system="jira",
        label="Jira Cloud",
        site_label="Adresse",
        site_hint="https://<name>.atlassian.net ohne Schrägstrich am Ende",
        # The same rule as ops/n8n/jira-site.js.
        site_pattern=re.compile(r"https://[a-z0-9][a-z0-9-]*\.atlassian\.net"),
        fields=(
            TemplateField(name="email", label="E-Mail des Atlassian-Kontos"),
            TemplateField(name="api_token", label="API-Token", secret=True),
        ),
        credential_type="jiraSoftwareCloudApi",
        credential_id="ConnJiraCred0001",
        credential_name="jira (angeschlossen)",
        repo_credential_id="JiraCredential01",
        workflows=(
            ("jira-read.json", "ConnJiraRead0001"),
            ("jira-write.json", "ConnJiraWrite001"),
            ("jira-meta.json", "ConnJiraMeta0001"),
        ),
        placeholder="https://jira-site.invalid",
        test_id="SCRUM-1",
    ),
    "zammad": _template(
        system="zammad",
        label="Zammad",
        site_label="Adresse",
        site_hint="https://<host> ohne Pfad und ohne Schrägstrich am Ende, für das Mock genau "
        "http://mocks:8100/zammad",
        # A public host name (no IP address, no port, no path) or exactly the mock (decision 0053).
        site_pattern=re.compile(
            r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"
            r"|http://mocks:8100/zammad"
        ),
        fields=(
            TemplateField(name="api_token", label="Zugriffstoken (ticket.agent)", secret=True),
        ),
        credential_type="httpHeaderAuth",
        credential_id="ConnZammadCred01",
        credential_name="zammad (angeschlossen)",
        repo_credential_id="ZammadTemplate01",
        workflows=(
            ("zammad-read.json", "ConnZammadRead01"),
            ("zammad-write.json", "ConnZammadWrit01"),
        ),
        placeholder="https://zammad-site.invalid",
        test_id="1",
        folder="templates",
        # Zammad's access token (api/intro).
        header_value="Token token={api_token}",
    ),
    "erpnext": _template(
        system="erpnext",
        label="ERPNext",
        site_label="Adresse",
        site_hint="https://<host> ohne Pfad und ohne Schrägstrich am Ende, etwa die Adresse bei "
        "Frappe Cloud; für das Mock genau http://mocks:8100/erpnext",
        # A public host name (no IP address, no port, no path) or exactly the mock (decision 0055).
        site_pattern=re.compile(
            r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"
            r"|http://mocks:8100/erpnext"
        ),
        fields=(
            TemplateField(name="api_key", label="API Key"),
            TemplateField(name="api_secret", label="API Secret", secret=True),
        ),
        credential_type="httpHeaderAuth",
        credential_id="ConnErpnextCred1",
        credential_name="erpnext (angeschlossen)",
        repo_credential_id="ErpnextTemplate1",
        workflows=(("erpnext-read.json", "ConnErpnextRead1"),),
        placeholder="https://erpnext-site.invalid",
        # A purchase order that does not exist: "not found" proves that ERPNext answered.
        test_id="PO-0",
        folder="templates",
        kind="erp",
        # Frappe's token authentication (framework/user/en/api/rest).
        header_value="token {api_key}:{api_secret}",
    ),
    "hubspot": _template(
        system="hubspot",
        label="HubSpot",
        site_label="Adresse",
        site_hint="genau https://api.hubapi.com; für das Mock genau http://mocks:8100/hubspot",
        # HubSpot's API has one host (decision 0055); or exactly the mock.
        site_pattern=re.compile(r"https://api\.hubapi\.com|http://mocks:8100/hubspot"),
        fields=(TemplateField(name="service_key", label="Service Key", secret=True),),
        credential_type="httpHeaderAuth",
        credential_id="ConnHubspotCred1",
        credential_name="hubspot (angeschlossen)",
        repo_credential_id="HubspotTemplate1",
        workflows=(("hubspot-read.json", "ConnHubspotRead1"),),
        placeholder="https://hubspot-site.invalid",
        # A company that does not exist: "not found" proves that HubSpot answered.
        test_id="1",
        folder="templates",
        kind="crm",
        # A service key is sent as a bearer token (account service keys).
        header_value="Bearer {service_key}",
    ),
    "lexware": _template(
        system="lexware",
        label="Lexware Office",
        site_label="Adresse",
        site_hint="genau https://api.lexware.io; für das Mock genau http://mocks:8100/lexware",
        # The Public API has one host (decision 0055); or exactly the mock.
        site_pattern=re.compile(r"https://api\.lexware\.io|http://mocks:8100/lexware"),
        fields=(TemplateField(name="api_key", label="API-Key (Public API)", secret=True),),
        credential_type="httpHeaderAuth",
        credential_id="ConnLexwareCred1",
        credential_name="lexware (angeschlossen)",
        repo_credential_id="LexwareTemplate1",
        workflows=(
            ("lexware-read.json", "ConnLexwareRead1"),
            ("lexware-write.json", "ConnLexwareWrit1"),
        ),
        placeholder="https://lexware-site.invalid",
        # A voucher that does not exist: "not found" proves that Lexware Office answered.
        test_id="00000000-0000-4000-8000-000000000000",
        folder="templates",
        kind="accounting",
        header_value="Bearer {api_key}",
    ),
    # Gmail with Google Workspace (decision 0060): signed in through Google, no form fields. The
    # site is the API's address from GMAIL_API_URL; the mails start at the time of connecting.
    "gmail": _template(
        system="gmail",
        label="Gmail",
        site_label="Adresse",
        site_hint=f"genau {GMAIL_SITE}; für das Mock genau {GMAIL_MOCK_SITE}",
        site_pattern=re.compile(f"{re.escape(GMAIL_SITE)}|{re.escape(GMAIL_MOCK_SITE)}"),
        fields=(),
        credential_type="gmailOAuth2",
        credential_id="ConnGmailCred001",
        credential_name="gmail (angeschlossen)",
        repo_credential_id="GmailTemplate001",
        workflows=(
            ("gmail-read.json", "ConnGmailRead001"),
            ("gmail-write.json", "ConnGmailWrit001"),
        ),
        placeholder="https://gmail-site.invalid",
        # A message that does not exist: "not found" proves that Gmail answered.
        test_id="0000000000000000",
        folder="templates",
        kind="mail",
        oauth=True,
    ),
    # A mailbox at GMX, WEB.DE, IONOS or STRATO (decision 0061): n8n reaches IMAP and SMTP through
    # mail-bridge, with the address and password as Basic Auth. The mails start at connecting.
    "imap": _template(
        system="imap",
        label="Postfach über IMAP/SMTP",
        site_label="Anbieter",
        site_hint="GMX, WEB.DE, IONOS oder STRATO",
        site_pattern=re.compile(
            re.escape(MAIL_BRIDGE)
            + "/(?:"
            + "|".join([key for key, _ in IMAP_PROVIDERS] + ["greenmail"])
            + ")"
        ),
        fields=(
            TemplateField(name="user", label="E-Mail-Adresse des Postfachs"),
            TemplateField(name="password", label="Passwort oder App-Passwort", secret=True),
        ),
        credential_type="httpBasicAuth",
        credential_id="ConnImapCred0001",
        credential_name="imap (angeschlossen)",
        repo_credential_id="ImapTemplate0001",
        workflows=(
            ("imap-read.json", "ConnImapRead0001"),
            ("imap-write.json", "ConnImapWrite001"),
        ),
        placeholder="https://imap-site.invalid",
        # A mail that never exists: mail-bridge signs in at IMAP and SMTP, then says "not found".
        test_id="0-i-0-0",
        folder="templates",
        kind="mail",
        site_options=tuple((f"{MAIL_BRIDGE}/{key}", label) for key, label in IMAP_PROVIDERS),
    ),
}
