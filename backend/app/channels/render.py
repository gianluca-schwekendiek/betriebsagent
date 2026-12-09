"""What the agent says in a conversation about the state of a case. Texts are German.

Model text (answers, reasons) is passed on unchanged; the channels show it as plain text.
"""

import uuid
from dataclasses import dataclass, replace
from typing import Any, Final

from app.approvals.interface import ApprovalInfo
from app.workflows.interface import CaseInfo

# Every channel says at the first interaction that an AI answers (CLAUDE.md).
AI_NOTICE: Final = (
    "Hier antwortet eine KI. Sie sucht im Wissen, liest Tickets und Kontakte und schlägt "
    "Änderungen nur vor: Jede Änderung prüft und gibt ein Mensch frei. Möchtest du lieber mit "
    "einem Menschen sprechen, schreib das einfach."
)
_STATUS: Final = {"open": "offen", "in_progress": "in Bearbeitung", "closed": "erledigt"}
_TAKES_OVER: Final = "Ein Mensch übernimmt dein Anliegen."
_HANDED_OVER: Final[dict[str, str]] = {
    "rejected": f"Der Vorschlag wurde abgelehnt. {_TAKES_OVER}",
    "not_executed": f"Die Änderung wurde nicht ausgeführt. {_TAKES_OVER}",
    "expired": f"Über den Vorschlag wurde nicht rechtzeitig entschieden. {_TAKES_OVER}",
    "cancelled": f"Der Vorschlag wurde zurückgezogen. {_TAKES_OVER}",
    "daily_limit_reached": f"Das Tageslimit für KI-Anfragen ist erreicht. {_TAKES_OVER}",
}
_SHORT_TEXT: Final = 300


@dataclass(frozen=True, slots=True, kw_only=True)
class Reply:
    """A message of the agent about one state of a case."""

    kind: str
    text: str
    sources: list[dict[str, str]] | None = None
    approval_id: uuid.UUID | None = None
    # Set when the model wrote the content: answer, proposal and its own hand-over.
    model: str | None = None


def _short(text: str) -> str:
    return text if len(text) <= _SHORT_TEXT else f"{text[:_SHORT_TEXT]} …"


# Invoice actions (milestone 6); they are decided in the web UI, not in a chat.
_INVOICE_ACTIONS: Final = {
    "book_invoice": "die Rechnung {invoice_number} buchen",
    "draft_query": "eine Rückfrage an {recipient} als Entwurf anlegen",
}


class _Missing(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return ""


def describe(action: str, args: dict[str, Any]) -> str:
    """The proposed action in one sentence part, for the person who asked."""
    ticket = str(args.get("ticket_id", ""))
    match action:
        case "create_ticket":
            return f"ein neues Ticket „{_short(str(args.get('subject', '')))}“ anlegen"
        case "comment_ticket":
            return f"Ticket {ticket} kommentieren: „{_short(str(args.get('text', '')))}“"
        case "set_ticket_status":
            status = _STATUS.get(str(args.get("status")), str(args.get("status")))
            return f"den Status von Ticket {ticket} auf „{status}“ setzen"
        case "assign_ticket":
            return f"Ticket {ticket} an {args.get('assignee_name')} zuweisen"
        case "send_mail":
            recipients = ", ".join(str(item) for item in args.get("recipients") or [])
            return f"eine Mail an {recipients} senden: „{_short(str(args.get('subject', '')))}“"
    return _INVOICE_ACTIONS.get(action, action).format_map(_Missing(args))


def _proposal(approval: ApprovalInfo | None) -> Reply:
    if approval is None:
        return Reply(kind="proposal", text="Mein Vorschlag wartet auf eine Freigabe.")
    text = (
        f"Mein Vorschlag: {describe(approval.action, approval.proposed_args)}. Ein Mensch prüft "
        "und entscheidet; erst dann wird etwas geändert."
    )
    return Reply(kind="proposal", text=text, approval_id=approval.id)


def _executed(approval: ApprovalInfo | None) -> Reply:
    if approval is None or approval.approved_args is None:
        return Reply(kind="result", text="Erledigt: Die freigegebene Änderung wurde ausgeführt.")
    execution = approval.execution
    number = execution.external_id if execution is not None else None
    suffix = f" (Ticket {number})" if number else ""
    text = f"Erledigt: {describe(approval.action, approval.approved_args)}{suffix}."
    return Reply(kind="result", text=text, approval_id=approval.id)


def _answer(info: CaseInfo) -> Reply:
    sources = [
        {
            "label": s.label,
            "title": s.title,
            "heading": s.heading,
            "source": s.source,
            "external_id": s.external_id,
        }
        for s in info.answer_sources
    ]
    return Reply(
        kind="answer", text=info.answer_text or "", sources=sources or None, model=info.model
    )


def _handed_over(info: CaseInfo) -> Reply:
    code = info.code or ""
    if code == "agent_handover":
        text = "Ich gebe dein Anliegen an einen Menschen weiter."
        if info.answer_text:
            text = f"{text} Begründung der KI: {info.answer_text}"
        return Reply(kind="handover", text=text, model=info.model)
    default = f"Das konnte ich nicht bearbeiten. {_TAKES_OVER}"
    return Reply(kind="handover", text=_HANDED_OVER.get(code, default))


def reply_for(info: CaseInfo, approval: ApprovalInfo | None) -> Reply | None:
    """The message for the current state of a case; None while the agent is still working."""
    match info.status, info.code:
        case "new", _:
            return None
        case "completed", "answered":
            return _answer(info)
        case "completed", _:
            return _executed(approval)
        case "waiting", _:
            return replace(_proposal(approval), model=info.model)
        case "unclear", _:
            text = (
                "Ob die Änderung ausgeführt wurde, ist unklar. Ein Mensch prüft das im Zielsystem."
            )
            return Reply(kind="result", text=text)
        case _:
            return _handed_over(info)
