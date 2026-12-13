"""Data types and errors of the contacts module (re-exported by app.contacts.interface)."""

import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal

# What the agent may use when it answers a mail of this contact (decision 0063):
# `blocked`: nothing, a person takes the mail over; `public`: public knowledge only, as on the
# phone, also for every sender without an entry; `own`: also the tickets, master data and mails
# of exactly the customer in the CRM the entry names.
ContactLevel = Literal["blocked", "public", "own"]
CONTACT_LEVELS: Final[tuple[ContactLevel, ...]] = ("blocked", "public", "own")
ChangeAction = Literal["create", "update", "delete"]

# An address (name@kunde.de) or a whole domain (@kunde.de). Matching ignores case.
_ADDRESS: Final = re.compile(
    r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@([a-z0-9-]{1,63}\.)+[a-z]{2,63}$"
)
_DOMAIN: Final = re.compile(r"^@([a-z0-9-]{1,63}\.)+[a-z]{2,63}$")
# A number of a customer in the CRM, for example K-1001.
_CUSTOMER: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,63}$")
MAX_PATTERN: Final = 254
MAX_CUSTOMER_NAME: Final = 200


class ContactError(Exception):
    """Base class of all contacts errors."""


class InvalidContactError(ContactError):
    """The entry breaks a rule. The message is for the person."""


class ContactExistsError(ContactError):
    """There is already an entry for this address or domain."""


class ContactNotFoundError(ContactError):
    """The entry does not exist (any more)."""


class ContactConflictError(ContactError):
    """Someone changed the entry since the page showed it."""


def normalize_pattern(raw: str) -> str:
    """`Name@Kunde.de` → `name@kunde.de`; `kunde.de` or `@kunde.de` → `@kunde.de`.

    Raises InvalidContactError.
    """
    value = raw.strip().lower()
    if value and "@" not in value:
        value = f"@{value}"
    if len(value) > MAX_PATTERN or not (_ADDRESS.match(value) or _DOMAIN.match(value)):
        raise InvalidContactError("Bitte eine Mail-Adresse oder eine Domain wie kunde.de angeben.")
    return value


def normalize_customer(level: ContactLevel, customer_id: str | None) -> str | None:
    """Only `own` names a customer, and it must name one. Raises InvalidContactError."""
    value = (customer_id or "").strip()
    if level != "own":
        if value:
            raise InvalidContactError("Nur die Stufe „Eigene Vorgänge“ nennt einen Kunden.")
        return None
    if not _CUSTOMER.match(value):
        raise InvalidContactError("Für „Eigene Vorgänge“ bitte einen Kunden aus dem CRM wählen.")
    return value


@dataclass(frozen=True, slots=True, kw_only=True)
class Contact:
    id: uuid.UUID
    pattern: str
    level: ContactLevel
    customer_id: str | None
    # The name the CRM gave when the entry was saved; only shown, never used for rights.
    customer_name: str | None
    version: int
    changed_by: uuid.UUID | None
    changed_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class Change:
    id: uuid.UUID
    pattern: str
    action: ChangeAction
    old_level: ContactLevel | None
    new_level: ContactLevel | None
    old_customer_id: str | None
    new_customer_id: str | None
    changed_by: uuid.UUID | None
    changed_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class SenderAccess:
    """What applies to one mail. `own` only with a passed sender check of the mailbox."""

    level: ContactLevel
    customer_id: str | None = None
