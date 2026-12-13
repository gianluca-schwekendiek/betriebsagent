"""Who a mail of the agent goes to (decision 0060). The code says it, never the model: an answer
goes to the sender of the answered mail, an ordered mail to the people named in the order."""

from typing import Any, Final

from app.workflows.models import MailCase

# How a person's request for a new mail reaches the agent; the prompt of the task `mail` knows it.
MAIL_ORDER: Final = "Auftrag: Schreibe eine neue Mail."
_TO: Final = "An: "


def order_text(recipients: list[str], wish: str) -> str:
    return "\n".join([MAIL_ORDER, f"{_TO}{', '.join(recipients)}", "Anliegen:", wish.strip()])


def addressed(
    args: dict[str, Any], answered: MailCase | None, request_text: str
) -> dict[str, Any] | None:
    """The proposal with its addresses set. None if the model names someone nobody named."""
    if answered is not None:
        return args | {
            "recipients": [answered.sender],
            "cc": [],
            "in_reply_to": answered.message_id,
        }
    lines = request_text.splitlines()
    if not lines or lines[0] != MAIL_ORDER:
        return args
    named = lines[1].removeprefix(_TO).strip() if len(lines) > 1 else ""
    if named:
        return args | {"recipients": named.split(", "), "cc": [], "in_reply_to": None}
    # Without the field, the order itself has to name the people.
    proposed = [str(address) for address in args.get("recipients") or ()]
    if any(address.lower() not in request_text.lower() for address in proposed):
        return None
    return args | {"cc": [], "in_reply_to": None}
