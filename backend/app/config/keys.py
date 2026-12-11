"""Checks of the values an admin may change: the same rules as at the start (decision 0046).

The rules belong to the modules that use the values; this file calls them via their interfaces.
"""

from decimal import Decimal, InvalidOperation
from typing import Final, get_args

from app.agent.interface import AgentConfigurationError, check_cost_limit
from app.approvals.interface import (
    ASSIGNEE_SETTINGS,
    TICKET_SYSTEMS,
    InvalidAccountsError,
    InvalidAssigneesError,
    parse_account_refs,
    parse_assignees,
)
from app.config.types import ConfigKey, InvalidConfigValueError
from app.core.settings import AccountingSystem, CrmSystem, ErpSystem, MailSystem, Settings

# Nine digits: far more than any history, and small enough for every integer type.
_MAX_DIGITS: Final = 9
# The ticket system of each list of people (08.12.2026).
_ASSIGNEE_SYSTEMS: Final[dict[str, str]] = {
    key: system for system, key in ASSIGNEE_SETTINGS.items()
}
# The systems of each other kind and the name of the kind on the page (decision 0055).
_SYSTEMS: Final[dict[str, tuple[str, tuple[str, ...]]]] = {
    "crm_system": ("CRM", get_args(CrmSystem)),
    "erp_system": ("ERP", get_args(ErpSystem)),
    "accounting_system": ("Buchhaltung", get_args(AccountingSystem)),
    "mail_system": ("Postfach", get_args(MailSystem)),
}


def start_text(key: ConfigKey, settings: Settings) -> str:
    """The start value from `.env` as text; empty for no daily limit."""
    value = getattr(settings, key)
    return "" if value is None else str(value)


def typed(key: ConfigKey, text: str) -> object:
    """The stored text as the type of the Settings field. Raises ValueError or ArithmeticError."""
    match key:
        case (
            "ticket_system"
            | "ticket_assignees"
            | "ticket_assignees_jira"
            | "ticket_assignees_zammad"
            | "crm_system"
            | "erp_system"
            | "accounting_system"
            | "mail_system"
            | "invoice_accounts_lexware"
        ):
            return text
        case "agent_daily_cost_limit_usd" | "eur_per_usd":
            return None if text == "" else Decimal(text)
        case "chat_history_messages" | "chat_history_chars":
            return int(text)


def _limit(text: str, settings: Settings) -> str:
    if text == "":
        limit = None
    else:
        try:
            limit = Decimal(text.replace(",", "."))
        except InvalidOperation:
            limit = Decimal("NaN")
        if not limit.is_finite() or limit < 0:
            msg = "Tagesgrenze: ein Betrag in USD ab 0, zum Beispiel 2 oder 2.50."
            raise InvalidConfigValueError(msg)
    try:
        check_cost_limit(settings.model_copy(update={"agent_daily_cost_limit_usd": limit}))
    except AgentConfigurationError as exc:
        msg = "Tagesgrenze: Mit echten Modellen braucht die API einen Betrag über 0 USD."
        raise InvalidConfigValueError(msg) from exc
    return "" if limit is None else format(limit, "f")


# A rate with more than six decimal places or above 1000 is a typing error, not a rate.
_RATE_MAX: Final = Decimal(1000)
_RATE_PLACES: Final = 6


def _rate(text: str) -> str:
    """Euro for one US dollar; empty: no rate, the start page shows USD only."""
    if text == "":
        return ""
    try:
        rate = Decimal(text.replace(",", "."))
    except InvalidOperation:
        rate = Decimal("NaN")
    exponent = rate.as_tuple().exponent if rate.is_finite() else 0
    places = -exponent if isinstance(exponent, int) else _RATE_PLACES + 1
    if not rate.is_finite() or not 0 < rate < _RATE_MAX or places > _RATE_PLACES:
        msg = "Kurs: Euro für 1 US-Dollar, zum Beispiel 0,93, höchstens sechs Nachkommastellen."
        raise InvalidConfigValueError(msg)
    return format(rate.normalize(), "f")


def normalize(key: ConfigKey, raw: str, settings: Settings) -> str:
    """Checks a new value and returns the text to store. Raises InvalidConfigValueError."""
    text = raw.strip()
    match key:
        case "ticket_system":
            if text not in TICKET_SYSTEMS:
                msg = "Ticketsystem: mock-tickets, jira oder zammad."
                raise InvalidConfigValueError(msg)
            return text
        case "ticket_assignees" | "ticket_assignees_jira" | "ticket_assignees_zammad":
            system = _ASSIGNEE_SYSTEMS[key]
            try:
                assignees = parse_assignees(text, system)
            except InvalidAssigneesError as exc:
                msg = (
                    "Zuständige: jede Person als Name=ID, durch Kommas getrennt;"
                    " jeder Name und jede ID nur einmal."
                )
                if system == "zammad":
                    msg += " Bei Zammad ist die ID die Nummer des Kontos, ab 2."
                raise InvalidConfigValueError(msg) from exc
            return ",".join(f"{name}={assignee_id}" for name, assignee_id in assignees.items())
        case "crm_system" | "erp_system" | "accounting_system" | "mail_system":
            kind, systems = _SYSTEMS[key]
            if text not in systems:
                msg = f"{kind}: {' oder '.join(systems)}."
                raise InvalidConfigValueError(msg)
            return text
        case "invoice_accounts_lexware":
            try:
                refs = parse_account_refs(text, "lexware")
            except InvalidAccountsError as exc:
                msg = (
                    "Konten für Lexware: jedes Konto als Kontonummer=Kategorie-ID, durch Kommas"
                    " getrennt; jede Kontonummer nur einmal."
                )
                raise InvalidConfigValueError(msg) from exc
            return ",".join(f"{number}={ref}" for number, ref in refs.items())
        case "agent_daily_cost_limit_usd" | "eur_per_usd":
            # Amounts and rates: a decimal number or empty.
            return _limit(text, settings) if key == "agent_daily_cost_limit_usd" else _rate(text)
        case "chat_history_messages" | "chat_history_chars":
            if not text.isascii() or not text.isdigit() or len(text) > _MAX_DIGITS:
                msg = "Chat-Verlauf: eine ganze Zahl ab 0; 0 schaltet den Verlauf ab."
                raise InvalidConfigValueError(msg)
            return str(int(text))
