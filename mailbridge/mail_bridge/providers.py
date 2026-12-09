"""The mail servers the adapter may reach (decision 0061).

Four providers with fixed hosts and ports, always with TLS and a checked certificate; the hosts
come from their help pages (docs/IMAP.md). A test server only when MAIL_BRIDGE_TEST_SERVER names
it, which compose.prod.yml never does: no request can make the adapter connect anywhere else.
"""

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True, slots=True, kw_only=True)
class Provider:
    key: str
    imap_host: str
    imap_port: int
    smtp_host: str
    smtp_port: int
    # Implicit TLS on both ports; only the test server speaks plain text.
    tls: bool = True
    # Folders to fall back on when the server marks none as \Sent or \Drafts (special use).
    sent: tuple[str, ...]
    drafts: tuple[str, ...]


PROVIDERS: Final[dict[str, Provider]] = {
    "gmx": Provider(
        key="gmx",
        imap_host="imap.gmx.net",
        imap_port=993,
        smtp_host="mail.gmx.net",
        smtp_port=465,
        sent=("Gesendet",),
        drafts=("Entwürfe",),
    ),
    "webde": Provider(
        key="webde",
        imap_host="imap.web.de",
        imap_port=993,
        smtp_host="smtp.web.de",
        smtp_port=465,
        sent=("SENT", "Gesendet"),
        drafts=("DRAFTS", "Entwürfe"),
    ),
    # IONOS documents no folder names; these are assumptions behind the special use.
    "ionos": Provider(
        key="ionos",
        imap_host="imap.ionos.de",
        imap_port=993,
        smtp_host="smtp.ionos.de",
        smtp_port=465,
        sent=("Sent", "Gesendete Objekte", "Gesendet"),
        drafts=("Drafts", "Entwürfe"),
    ),
    "strato": Provider(
        key="strato",
        imap_host="imap.strato.de",
        imap_port=993,
        smtp_host="smtp.strato.de",
        smtp_port=465,
        sent=("Sent Items",),
        drafts=("Drafts",),
    ),
}
# GreenMail in the tests (docker-compose.yml): plain IMAP and SMTP on its default ports.
TEST_KEY: Final = "greenmail"


def provider(key: str, test_server: str | None) -> Provider | None:
    """The provider of a key, the test server only if it is configured; else None."""
    if key in PROVIDERS:
        return PROVIDERS[key]
    if key == TEST_KEY and test_server:
        return Provider(
            key=TEST_KEY,
            imap_host=test_server,
            imap_port=3143,
            smtp_host=test_server,
            smtp_port=3025,
            tls=False,
            sent=("Sent",),
            drafts=("Drafts",),
        )
    return None
