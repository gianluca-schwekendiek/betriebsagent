"""The write tool of the phone task (decision 0038): one new ticket, without a contact.

Callers are not identified, so the model cannot name a contact; the code sets none. The name of
the function is the name of the action that approvals checks.
"""

from typing import Literal


class PhoneWriteToolCalledError(RuntimeError):
    """The body of the write tool was reached. It must never run: writes need an approval."""


# The parameters are the schema for the model; the body must never use them.
async def create_ticket(
    *,
    subject: str,  # noqa: ARG001
    description: str,  # noqa: ARG001
    category: str,  # noqa: ARG001
    urgency: Literal["low", "normal", "high"],  # noqa: ARG001
    reason: str,  # noqa: ARG001
) -> str:
    """Propose one new ticket with the caller's concern. A person decides; this tool writes nothing.

    Args:
        subject: Subject in one line, at most 200 characters.
        description: What the caller wants, in their words; a name or callback number only if the
            caller said it.
        category: One word without spaces or umlauts, for example general, delivery or billing.
        urgency: Urgency.
        reason: Why this ticket is needed, in one or two sentences.
    """
    raise PhoneWriteToolCalledError
