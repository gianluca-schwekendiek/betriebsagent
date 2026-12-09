"""Formats and rules of the actions that need an approval.

Every field of an action must be given: a missing value never gets a default, so an approved
action means exactly what was shown. An incompatible change needs a new `version`.
"""

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Annotated, Any, Final, Literal, get_args

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from app.core.settings import AccountingSystem, MailSystem, Settings

ActionName = Literal[
    "create_ticket",
    "comment_ticket",
    "set_ticket_status",
    "assign_ticket",
    "book_invoice",
    "draft_query",
    "send_mail",
]
CREATE_TICKET: Final = "create_ticket"
COMMENT_TICKET: Final = "comment_ticket"
SET_TICKET_STATUS: Final = "set_ticket_status"
ASSIGN_TICKET: Final = "assign_ticket"
BOOK_INVOICE: Final = "book_invoice"
DRAFT_QUERY: Final = "draft_query"
SEND_MAIL: Final = "send_mail"
# Incoming invoices (milestone 6), area finance: the mocks, the start value of the settings.
ACCOUNTING_SYSTEM: Final = "mock-accounting"
MAIL_SYSTEM: Final = "mock-mail"
# Since decision 0055 a booking goes to the configured accounting system, a draft to the configured
# mailbox, as ticket actions go to the configured ticket system.
ACCOUNTING_SYSTEMS: Final = frozenset(get_args(AccountingSystem))
MAIL_SYSTEMS: Final = frozenset(get_args(MailSystem))
# The kind of system an action writes to; each kind has one configured system.
SystemKind = Literal["ticket", "accounting", "mail"]

# The ticket systems an action may write to; `ActionPolicy.ticket_system` picks one of them.
TicketSystem = Literal["mock-tickets", "jira", "zammad"]
TICKET_SYSTEMS: Final = frozenset({"mock-tickets", "jira", "zammad"})

# Ticket numbers per system, the same patterns as in the write pipelines.
_TICKET_IDS: Final[Mapping[str, re.Pattern[str]]] = {
    "mock-tickets": re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}"),
    "jira": re.compile(r"SCRUM-[1-9][0-9]{0,9}"),
    # Zammad's ticket ID, not the displayed number (decision 0053).
    "zammad": re.compile(r"[1-9][0-9]{0,9}"),
}
# The mock team from data/seed/tickets.csv: used when no list is set and the mock is the target.
_MOCK_ASSIGNEES: Final[Mapping[str, str]] = {"support-1": "support-1", "support-2": "support-2"}
_ASSIGNEE_NAME: Final = re.compile(r"[A-Za-z0-9ÄÖÜäöüß][A-Za-z0-9ÄÖÜäöüß ._-]{0,49}")
# Jira account IDs and the mock's free text; at most 100 characters like TicketUpdate.assignee.
_ASSIGNEE_ID: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9:_-]{0,99}")
# Zammad: the ID of a user, a number from 2 (1 is the system user "-", no owner).
_ZAMMAD_ID: Final = re.compile(r"[2-9]|[1-9][0-9]{1,9}")
# One list of people per ticket system (08.12.2026): the setting and its variable in `.env`.
ASSIGNEE_SETTINGS: Final[Mapping[str, str]] = {
    "mock-tickets": "ticket_assignees",
    "jira": "ticket_assignees_jira",
    "zammad": "ticket_assignees_zammad",
}
ASSIGNEE_VARIABLES: Final[Mapping[str, str]] = {
    system: key.upper() for system, key in ASSIGNEE_SETTINGS.items()
}
# The expense accounts of the test company (data/knowledge/finanzen/kontenrahmen-auszug.pdf); used
# when INVOICE_ACCOUNTS is empty.
_MOCK_ACCOUNTS: Final[Mapping[str, str]] = {"6815": "Bürobedarf", "6800": "Porto und Versand"}
_ACCOUNT_NUMBER: Final = re.compile(r"[0-9]{4,8}")
_ACCOUNT_NAME: Final = re.compile(r"[A-Za-z0-9ÄÖÜäöüß][A-Za-z0-9ÄÖÜäöüß ._&/-]{0,59}")
# What an accounting system books on instead of the account number (decision 0055): Lexware
# Office's posting categories. Systems without an entry book on the number itself.
ACCOUNT_REF_SETTINGS: Final[Mapping[str, str]] = {"lexware": "invoice_accounts_lexware"}
_ACCOUNT_REF: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")


class InvalidActionError(Exception):
    """The action is not allowed or its arguments are invalid. Names fields, never values."""

    def __init__(self, *fields: str) -> None:
        super().__init__(", ".join(fields))
        self.fields = fields


class UnknownActionVersionError(Exception):
    """The stored action was created by an incompatible version of the code."""


class InvalidAssigneesError(ValueError):
    """`TICKET_ASSIGNEES` is malformed. Names the position, never the value."""


class InvalidAccountsError(ValueError):
    """`INVOICE_ACCOUNTS` is malformed. Names the position, never the value."""


def _is_control(char: str) -> bool:
    return unicodedata.category(char) == "Cc"


def _single_line(value: str) -> str:
    if any(_is_control(char) for char in value):
        msg = "must not contain control characters"
        raise ValueError(msg)
    return value


def _multi_line(value: str) -> str:
    if any(_is_control(char) and char not in "\n\t" for char in value):
        msg = "must not contain control characters except line breaks and tabs"
        raise ValueError(msg)
    return value


def parse_assignees(value: str, system: str = "mock-tickets") -> dict[str, str]:
    """Parse comma-separated `name=id` pairs. Names and IDs must be unique. Zammad knows its
    people by number (decision 0053), so its IDs are digits."""
    result: dict[str, str] = {}
    if not value.strip():
        return result
    variable = ASSIGNEE_VARIABLES.get(system, "TICKET_ASSIGNEES")
    for position, pair in enumerate(value.split(","), start=1):
        name, sep, assignee_id = (part.strip() for part in pair.partition("="))
        valid_id = (_ZAMMAD_ID if system == "zammad" else _ASSIGNEE_ID).fullmatch(assignee_id)
        if not sep or not _ASSIGNEE_NAME.fullmatch(name) or not valid_id:
            msg = f"{variable}: entry {position} is not a valid name=id pair"
            raise InvalidAssigneesError(msg)
        if name in result or assignee_id in result.values():
            msg = f"{variable}: entry {position} repeats a name or an id"
            raise InvalidAssigneesError(msg)
        result[name] = assignee_id
    return result


def parse_accounts(value: str) -> dict[str, str]:
    """Parse comma-separated `number=name` pairs of expense accounts. Numbers must be unique."""
    result: dict[str, str] = {}
    if not value.strip():
        return result
    for position, pair in enumerate(value.split(","), start=1):
        number, sep, name = (part.strip() for part in pair.partition("="))
        if not sep or not _ACCOUNT_NUMBER.fullmatch(number) or not _ACCOUNT_NAME.fullmatch(name):
            msg = f"INVOICE_ACCOUNTS: entry {position} is not a valid number=name pair"
            raise InvalidAccountsError(msg)
        if number in result:
            msg = f"INVOICE_ACCOUNTS: entry {position} repeats a number"
            raise InvalidAccountsError(msg)
        result[number] = name
    return result


def parse_account_refs(value: str, system: str) -> dict[str, str]:
    """Parse comma-separated `number=reference` pairs: what an accounting system books an
    account number on. Numbers must be unique."""
    result: dict[str, str] = {}
    if not value.strip():
        return result
    variable = ACCOUNT_REF_SETTINGS.get(system, "INVOICE_ACCOUNTS").upper()
    for position, pair in enumerate(value.split(","), start=1):
        number, sep, reference = (part.strip() for part in pair.partition("="))
        valid = _ACCOUNT_NUMBER.fullmatch(number) and _ACCOUNT_REF.fullmatch(reference)
        if not sep or not valid:
            msg = f"{variable}: entry {position} is not a valid number=reference pair"
            raise InvalidAccountsError(msg)
        if number in result:
            msg = f"{variable}: entry {position} repeats a number"
            raise InvalidAccountsError(msg)
        result[number] = reference
    return result


@dataclass(frozen=True, slots=True, kw_only=True)
class ActionPolicy:
    """What the configuration allows: the one ticket system, the people to assign to and the
    expense accounts an invoice may be booked on.

    `usable_systems`: the ticket systems that are set up now (decisions 0030, 0053). An approval
    that already exists keeps its own system and may be decided and executed while that system
    is usable; None means only the configured one, as before.

    `assignees` are the people of the configured system; `assignees_by_system` holds one list per
    ticket system (08.12.2026), so an approval of another system is checked against its own.

    `accounting_system` and `mail_system` are the configured systems of bookings and drafts
    (decision 0055); `account_refs_by_system` what an accounting system books an account on.
    """

    ticket_system: TicketSystem
    assignees: Mapping[str, str] = field(default_factory=dict)
    invoice_accounts: Mapping[str, str] = field(default_factory=lambda: dict(_MOCK_ACCOUNTS))
    usable_systems: frozenset[str] | None = None
    assignees_by_system: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    accounting_system: AccountingSystem = "mock-accounting"
    mail_system: MailSystem = "mock-mail"
    account_refs_by_system: Mapping[str, Mapping[str, str]] = field(default_factory=dict)

    def configured(self, kind: SystemKind) -> str:
        """The system an action of this kind writes to now."""
        match kind:
            case "ticket":
                return self.ticket_system
            case "accounting":
                return self.accounting_system
            case "mail":
                return self.mail_system

    def allows(self, system: str, *, existing: bool, kind: SystemKind = "ticket") -> bool:
        """A new proposal writes to the configured system; an existing approval to its own one
        while it is usable."""
        if not existing or self.usable_systems is None:
            return system == self.configured(kind)
        return system in self.usable_systems

    def account_ref(self, system: str, account: str) -> str | None:
        """What a booking on this account is sent as: the number itself, or the system's own
        reference for it (decision 0055); None if the system has no reference for the account."""
        if system not in ACCOUNT_REF_SETTINGS:
            return account
        return self.account_refs_by_system.get(system, {}).get(account)

    def assignees_for(self, system: str) -> Mapping[str, str]:
        """The people a ticket of this system may be assigned to."""
        if system in self.assignees_by_system:
            return self.assignees_by_system[system]
        return self.assignees if system == self.ticket_system else {}

    @classmethod
    def from_settings(cls, settings: Settings) -> ActionPolicy:
        """Raises InvalidAssigneesError or InvalidAccountsError, so a wrong list stops the start
        of the API."""
        by_system = {
            system: parse_assignees(getattr(settings, key), system)
            for system, key in ASSIGNEE_SETTINGS.items()
        }
        # Without a list, the mock team of the seed data; nobody for Jira and Zammad.
        by_system["mock-tickets"] = by_system["mock-tickets"] or dict(_MOCK_ASSIGNEES)
        accounts = parse_accounts(settings.invoice_accounts) or dict(_MOCK_ACCOUNTS)
        refs = {
            system: parse_account_refs(getattr(settings, key), system)
            for system, key in ACCOUNT_REF_SETTINGS.items()
        }
        return cls(
            ticket_system=settings.ticket_system,
            assignees=by_system[settings.ticket_system],
            assignees_by_system=by_system,
            invoice_accounts=accounts,
            accounting_system=settings.accounting_system,
            mail_system=settings.mail_system,
            account_refs_by_system=refs,
        )

    def system_for(self, action: str) -> str:
        """The system a new proposal of this action writes to: from the code and the
        configuration, never from the model."""
        rule = ACTION_RULES.get(action)
        if rule is None:
            raise InvalidActionError("action")
        return self.configured(rule.kind)


_TicketId = Annotated[str, Field(min_length=1, max_length=64), AfterValidator(_single_line)]


class CreateTicketAction(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    subject: Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_single_line)]
    description: Annotated[str, Field(max_length=20_000), AfterValidator(_multi_line)]
    category: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,30}$")]
    urgency: Literal["low", "normal", "high"]
    contact_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")] | None


class CommentTicketAction(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    ticket_id: _TicketId
    text: Annotated[str, Field(min_length=1, max_length=20_000), AfterValidator(_multi_line)]


class SetTicketStatusAction(BaseModel):
    """One change per action: the Jira pipeline accepts either a status or an assignee."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    ticket_id: _TicketId
    # `waiting` exists in the canonical model, but the Jira pipeline cannot set it.
    status: Literal["open", "in_progress", "closed"]


class AssignTicketAction(BaseModel):
    """Name and id both belong to the approved action, so a changed list cannot swap the person."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    ticket_id: _TicketId
    assignee_name: Annotated[str, Field(min_length=1, max_length=50)]
    assignee_id: Annotated[str, Field(min_length=1, max_length=100)]


TicketAction = CreateTicketAction | CommentTicketAction | SetTicketStatusAction | AssignTicketAction

_Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]
# As long as the canonical booking allows (DocumentDraft.reference).
_ShortId = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,19}$")]
_Money = Annotated[str, Field(pattern=r"^-?[0-9]{1,10}\.[0-9]{2}$")]
_Rate = Annotated[str, Field(pattern=r"^[0-9]{1,3}(\.[0-9]{1,2})?$")]
_Date = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]
_Line = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_single_line)]


class BookingLineArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    description: _Line
    # Whole numbers only: the accounting system books no fractions.
    quantity: Annotated[str, Field(pattern=r"^[0-9]{1,9}$")]
    unit_price: _Money
    tax_rate: _Rate


class BookInvoiceAction(BaseModel):
    """Book an incoming invoice and file its original in one step (decision 0037). The file is
    stored with the case; its SHA-256 belongs to the action, so another file is never filed."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    invoice_id: Annotated[str, Field(pattern=r"^[0-9a-f-]{36}$")]
    # The supplier's ID in the accounting system: Lexware Office uses UUIDs (decision 0055).
    supplier_id: _Id
    supplier_name: _Line
    invoice_number: Annotated[str, Field(min_length=1, max_length=50), AfterValidator(_single_line)]
    invoice_date: _Date
    due_date: _Date
    order_reference: _ShortId | None
    currency: Literal["EUR"]
    net_total: _Money
    tax_total: _Money
    gross_total: _Money
    account: Annotated[str, Field(pattern=r"^[0-9]{4,8}$")]
    account_name: Annotated[str, Field(min_length=1, max_length=60)]
    lines: list[BookingLineArgs] = Field(max_length=500)
    file_name: _Line
    file_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class DraftQueryAction(BaseModel):
    """A query to the supplier as a draft in the agent's mailbox. Creating it sends nothing."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    invoice_id: Annotated[str, Field(pattern=r"^[0-9a-f-]{36}$")]
    recipient: Annotated[str, Field(pattern=r"^[^@\s]{1,64}@[^@\s]{1,189}$")]
    subject: Annotated[str, Field(min_length=1, max_length=300), AfterValidator(_single_line)]
    text: Annotated[str, Field(min_length=1, max_length=20_000), AfterValidator(_multi_line)]


# One plain address: no name, space, line break or separator could add recipients or headers.
_Address = Annotated[str, Field(pattern=r"^[^@\s,;<>]{1,64}@[^@\s,;<>]{1,189}$")]


class SendMailAction(BaseModel):
    """Send a mail from the agent's mailbox (decision 0060); with `in_reply_to` as an answer in
    the conversation of that message of the mailbox. Until it is approved, the draft exists only
    in the approval, not in the mailbox."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    recipients: list[_Address] = Field(min_length=1, max_length=20)
    cc: list[_Address] = Field(max_length=20)
    subject: Annotated[str, Field(min_length=1, max_length=300), AfterValidator(_single_line)]
    text: Annotated[str, Field(min_length=1, max_length=20_000), AfterValidator(_multi_line)]
    in_reply_to: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")] | None


InvoiceAction = BookInvoiceAction | DraftQueryAction
MailAction = SendMailAction
Action = TicketAction | InvoiceAction | MailAction


@dataclass(frozen=True, slots=True)
class ActionRule:
    """Where an action may write and who may decide about it."""

    model: type[Action]
    version: int
    systems: frozenset[str]
    area: str
    roles: frozenset[str]
    # Ticket actions write only to the one ticket system of the configuration; since decision
    # 0055 bookings and drafts likewise to the configured accounting system and mailbox.
    kind: SystemKind = "ticket"
    # The fields a person may change when deciding; None: every field.
    changeable: frozenset[str] | None = None

    @property
    def follows_ticket_system(self) -> bool:
        return self.kind == "ticket"


def _ticket_rule(model: type[TicketAction]) -> ActionRule:
    return ActionRule(
        model=model,
        version=1,
        systems=TICKET_SYSTEMS,
        area="support",
        roles=frozenset({"employee", "management"}),
        kind="ticket",
    )


def _invoice_rule(
    model: type[InvoiceAction], kind: SystemKind, systems: frozenset[str], changeable: set[str]
) -> ActionRule:
    return ActionRule(
        model=model,
        version=1,
        systems=systems,
        area="finance",
        roles=frozenset({"accounting", "management"}),
        kind=kind,
        changeable=frozenset(changeable),
    )


# The codes match app.auth.interface (checked by a test). Of the systems, only the one in the
# policy is allowed at a time.
ACTION_RULES: Final[Mapping[str, ActionRule]] = {
    CREATE_TICKET: _ticket_rule(CreateTicketAction),
    COMMENT_TICKET: _ticket_rule(CommentTicketAction),
    SET_TICKET_STATUS: _ticket_rule(SetTicketStatusAction),
    ASSIGN_TICKET: _ticket_rule(AssignTicketAction),
    # The checks of the workflow stand behind every other value of a booking (decision 0037).
    BOOK_INVOICE: _invoice_rule(
        BookInvoiceAction, "accounting", ACCOUNTING_SYSTEMS, {"account", "account_name"}
    ),
    DRAFT_QUERY: _invoice_rule(DraftQueryAction, "mail", MAIL_SYSTEMS, {"subject", "text"}),
    # Mails of the agent go out only after management approved them (decision 0060); the
    # conversation it answers stays as proposed.
    SEND_MAIL: ActionRule(
        model=SendMailAction,
        version=1,
        systems=MAIL_SYSTEMS,
        area="support",
        roles=frozenset({"management"}),
        kind="mail",
        changeable=frozenset({"recipients", "cc", "subject", "text"}),
    ),
}


def _check_policy(action: Action, system: str, policy: ActionPolicy) -> None:
    if isinstance(action, BookInvoiceAction) and (
        policy.invoice_accounts.get(action.account) != action.account_name
        or policy.account_ref(system, action.account) is None
    ):
        raise InvalidActionError("account", "account_name")
    ticket_id = getattr(action, "ticket_id", None)
    if ticket_id is not None and not _TICKET_IDS[system].fullmatch(ticket_id):
        raise InvalidActionError("ticket_id")
    if (
        isinstance(action, AssignTicketAction)
        and policy.assignees_for(system).get(action.assignee_name) != action.assignee_id
    ):
        raise InvalidActionError("assignee_name", "assignee_id")


def validate_action(
    action: str,
    version: int,
    system: str,
    area: str,
    args: Mapping[str, Any],
    *,
    policy: ActionPolicy,
    existing: bool = False,
) -> Action:
    """`existing`: an approval that is decided or executed, not a new proposal (see
    `ActionPolicy.allows`)."""
    rule = ACTION_RULES.get(action)
    if rule is None:
        raise InvalidActionError("action")
    if version != rule.version:
        raise UnknownActionVersionError(f"{action} {version}")
    if system not in rule.systems or not policy.allows(system, existing=existing, kind=rule.kind):
        raise InvalidActionError("system")
    if area != rule.area:
        raise InvalidActionError("area")
    try:
        checked = rule.model.model_validate(dict(args))
    except ValidationError as exc:
        # Do not chain: the validation error contains the rejected values.
        fields = sorted({str(e["loc"][0]) if e["loc"] else "args" for e in exc.errors()})
        raise InvalidActionError(*fields) from None
    _check_policy(checked, system, policy)
    return checked


def fingerprint(action: str, version: int, system: str, area: str, args: Mapping[str, Any]) -> str:
    """Identifies exactly one action with its arguments. It depends on content: never log it."""
    content = {
        "action": action,
        "version": version,
        "system": system,
        "area": area,
        "args": dict(args),
    }
    data = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(data.encode("ascii")).hexdigest()
