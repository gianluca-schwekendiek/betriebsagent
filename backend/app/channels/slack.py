"""Slack in Socket Mode: direct messages to the app, decisions by button and dialog (0033).

Only direct messages: answers use the knowledge rights of the person who asked, so no member of a
channel may read them. Text of people and the model goes to Slack as plain text, never as markup.
Who decides is read from the link of the Slack account; rights, fingerprint and deadlines are
checked by the approvals module on every click.
"""

import asyncio
import contextlib
import json
import logging
import re
import time
import unicodedata
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final
from urllib.parse import quote

from slack_bolt.adapter.socket_mode.async_handler import AsyncSocketModeHandler
from slack_bolt.async_app import AsyncAck, AsyncApp
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient

from app.approvals.interface import (
    CREATE_TICKET,
    ApprovalConflictError,
    ApprovalInfo,
    ApprovalNotFoundError,
    ApprovalService,
    Decider,
    Decision,
    InvalidActionError,
    NotAllowedError,
    may_decide,
)
from app.auth.interface import AuthService
from app.channels.links import SlackLinks
from app.channels.render import AI_NOTICE, describe
from app.channels.service import ConversationService
from app.channels.types import (
    AccountNotActiveError,
    ConversationBusyError,
    ConversationNotFoundError,
    InvalidMessageError,
    MessageConflictError,
    MessageSource,
    Outgoing,
)
from app.core.settings import SecretNotFoundError, Settings
from app.workflows.interface import DailyLimitReachedError

log = logging.getLogger("app.channels.slack")

# File names in the secrets folder, not the tokens.
BOT_TOKEN: Final = "slack_bot_token"  # noqa: S105
# The daily limit of a person is reached (decision 0064).
DAILY_LIMIT: Final = (
    "Deine Tagesgrenze für Anfragen an die KI ist erreicht. Ab Mitternacht geht es wieder."
)
APP_TOKEN: Final = "slack_app_token"  # noqa: S105
APPROVE: Final = "approval_approve"
REJECT: Final = "approval_reject"
CHANGE: Final = "approval_change"
CHANGE_VIEW: Final = "approval_change"
# Link buttons to the knowledge page, one per source: open_source_0, open_source_1, ...
OPEN_SOURCE: Final = "open_source"

_SECTION_LIMIT: Final = 3_000
# Delivery: at most this many replies per round; Slack allows about one message per second and
# channel. Temporary errors pause the delivery.
_DELIVERY_BATCH: Final = 10
_RATE_LIMITED: Final = 429
_SERVER_ERROR: Final = 500
_DEFAULT_PAUSE: Final = 30.0
_TEMPORARY_ERRORS: Final = frozenset(
    {"ratelimited", "internal_error", "fatal_error", "service_unavailable", "request_timeout"}
)
_RECONNECT_SECONDS: Final = 30.0
_REF_PARTS: Final = 4
_OPEN_SOURCE_ACTION: Final = re.compile(rf"^{OPEN_SOURCE}_\d+$")
# Slack: a button text has at most 75 characters, a link at most 3,000.
_SOURCE_BUTTONS: Final = 5
_BUTTON_TEXT: Final = 75
_URL_LIMIT: Final = 3_000
_INPUT_LIMIT: Final = 3_000
# Values of a proposal shown before the buttons; a message holds at most 50 blocks.
_VALUE_BLOCKS: Final = 20
_VALUE_LABEL: Final = {
    "subject": "Betreff",
    "description": "Beschreibung",
    "category": "Kategorie",
    "urgency": "Dringlichkeit",
    "contact_id": "Kontakt",
    "ticket_id": "Ticket",
    "text": "Text",
    "status": "Neuer Status",
    "assignee_name": "Zuständig",
    "assignee_id": "Kennung der zuständigen Person",
    "recipients": "An",
    "cc": "CC",
    "in_reply_to": "Antwort auf",
}
_LINK_COMMAND: Final = re.compile(r"^\s*verbinden\s+([A-Za-z0-9 -]{8,12})\s*$", re.IGNORECASE)
_KIND_LABEL: Final = {
    "notice": "Hinweis",
    "proposal": "Vorschlag zur Freigabe",
    "result": "Ergebnis",
    "handover": "An einen Menschen übergeben",
    "error": "Hinweis",
}
_HIDDEN_CATEGORIES: Final = frozenset({"Cc", "Cf", "Co", "Cn", "Cs", "Zl", "Zp", "Zs"})
# Variation selectors: invisible, but they change how the character before looks.
_HIDDEN_RANGES: Final = ((0xFE00, 0xFE0F), (0xE0100, 0xE01EF))
_LINK_HINT: Final = (
    "Bitte verknüpfe zuerst dein Konto: Öffne in der Web-UI die Seite „Chat“, erzeuge dort einen "
    "Code und schreib mir hier „verbinden“ und den Code, zum Beispiel: verbinden ABCD-EFGH."
)
_CONFLICTS: Final = {
    "outdated": "Der Vorschlag hat sich geändert. Bitte den neuen Vorschlag ansehen.",
    "expired": "Die Anfrage ist abgelaufen.",
    "approved": "Die Anfrage wurde schon freigegeben.",
    "rejected": "Die Anfrage wurde schon abgelehnt.",
    "cancelled": "Die Anfrage wurde zurückgezogen.",
}
_STATUS_OPTIONS: Final = (
    ("open", "offen"),
    ("in_progress", "in Bearbeitung"),
    ("closed", "erledigt"),
)
_URGENCY_OPTIONS: Final = (("low", "niedrig"), ("normal", "normal"), ("high", "hoch"))


def slack_tokens(settings: Settings) -> tuple[str, str] | None:
    """Bot and app token, or None if the Slack channel is not set up."""
    try:
        bot = settings.read_slack_secret(BOT_TOKEN).get_secret_value()
        app = settings.read_slack_secret(APP_TOKEN).get_secret_value()
    except SecretNotFoundError:
        return None
    return bot, app


def _hidden(char: str) -> bool:
    if char in "\n\t ":
        return False
    code = ord(char)
    in_range = any(low <= code <= high for low, high in _HIDDEN_RANGES)
    return in_range or unicodedata.category(char) in _HIDDEN_CATEGORIES


def reveal_hidden(text: str) -> str:
    """Show invisible and control characters as [U+XXXX], like the web UI; keeps line breaks."""
    return "".join(f"[U+{ord(char):04X}]" if _hidden(char) else char for char in text)


def escape(text: str) -> str:
    """For the notification text, which Slack reads as markup: no mentions, no links."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _plain(text: str) -> dict[str, Any]:
    return {"type": "plain_text", "text": text, "emoji": False}


def text_blocks(text: str) -> list[dict[str, Any]]:
    """The text in sections of at most 3,000 characters, as plain text."""
    shown = reveal_hidden(text) or " "
    return [
        {"type": "section", "text": _plain(shown[start : start + _SECTION_LIMIT])}
        for start in range(0, len(shown), _SECTION_LIMIT)
    ]


@dataclass(frozen=True, slots=True)
class SlackPlace:
    """Where a conversation lives in Slack: a thread in a direct message channel."""

    team: str
    channel: str
    thread: str

    @property
    def ref(self) -> str:
        return f"slack:{self.team}:{self.channel}:{self.thread}"

    @classmethod
    def parse(cls, ref: str) -> SlackPlace | None:
        parts = ref.split(":")
        if len(parts) != _REF_PARTS or parts[0] != "slack":
            return None
        return cls(team=parts[1], channel=parts[2], thread=parts[3])


def message_blocks(
    outgoing: Outgoing, approval: ApprovalInfo | None, origin: str
) -> list[dict[str, Any]]:
    """A reply of the agent; a proposal gets buttons if the person may decide about it."""
    label = _KIND_LABEL.get(outgoing.kind)
    header = "KI-Assistent" + (f" · {label}" if label else "")
    blocks: list[dict[str, Any]] = [{"type": "context", "elements": [_plain(header)]}]
    blocks += text_blocks(outgoing.text)
    if outgoing.sources:
        names = "; ".join(f"[{s.label}] {s.title}, {s.heading}" for s in outgoing.sources)
        blocks.append({"type": "context", "elements": [_plain(reveal_hidden(names)[:2_000])]})
        links = _source_buttons(outgoing.sources, origin)
        if links:
            blocks.append({"type": "actions", "block_id": "sources", "elements": links})
    if outgoing.kind == "proposal" and outgoing.approval_id is not None:
        blocks += _decision_blocks(outgoing.approval_id, approval, origin)
    return blocks


def _value_blocks(args: Mapping[str, Any]) -> list[dict[str, Any]] | None:
    """Every value of a proposal, one section each and never folded: whoever decides here sees
    what will be executed, as on the approval page (decision 0026). None if one does not fit."""
    blocks: list[dict[str, Any]] = []
    for name, value in args.items():
        listed = ", ".join(map(str, value)) if isinstance(value, list) else value
        shown = "(leer)" if listed is None or listed == "" else str(listed)
        text = reveal_hidden(f"{_VALUE_LABEL.get(name, name)}: {shown}")
        if len(text) > _SECTION_LIMIT:
            return None
        blocks.append({"type": "section", "text": _plain(text), "expand": True})
    return blocks if len(blocks) <= _VALUE_BLOCKS else None


def knowledge_url(origin: str, source: str, external_id: str) -> str:
    """The document on the knowledge page; each part of a file path is encoded on its own."""
    parts = "/".join(quote(part, safe="") for part in external_id.split("/"))
    return f"{origin}/wissen/{quote(source, safe='')}/{parts}"


def _source_buttons(sources: tuple[MessageSource, ...], origin: str) -> list[dict[str, Any]]:
    """Link buttons with the title as plain text, so no markup in a title can act. The page
    checks the rights of whoever opens it (decision 0048)."""
    buttons: list[dict[str, Any]] = []
    for source in sources:
        if source.external_id is None or len(buttons) == _SOURCE_BUTTONS:
            continue
        url = knowledge_url(origin, source.source, source.external_id)
        text = reveal_hidden(f"[{source.label}] {source.title}")
        if len(text) > _BUTTON_TEXT:
            text = text[: _BUTTON_TEXT - 1] + "…"
        if len(url) <= _URL_LIMIT:
            buttons.append(
                {
                    "type": "button",
                    "action_id": f"{OPEN_SOURCE}_{len(buttons)}",
                    "text": _plain(text),
                    "url": url,
                }
            )
    return buttons


def _decision_blocks(
    approval_id: uuid.UUID, approval: ApprovalInfo | None, origin: str
) -> list[dict[str, Any]]:
    link = f"<{origin}/freigaben/{approval_id}|In der Web-UI öffnen>"
    if approval is None or approval.status != "pending":
        text = f"Entscheiden kannst du in der Web-UI. {link}"
        return [{"type": "context", "elements": [{"type": "mrkdwn", "text": text}]}]
    values = _value_blocks(approval.proposed_args)
    if values is None:
        text = f"Der Vorschlag ist zu lang für Slack. Prüfen und entscheiden: {link}"
        return [{"type": "context", "elements": [{"type": "mrkdwn", "text": text}]}]
    value = json.dumps({"a": str(approval.id), "f": approval.fingerprint})
    buttons = [
        {"type": "button", "action_id": APPROVE, "text": _plain("Freigeben"), "style": "primary"},
        {"type": "button", "action_id": CHANGE, "text": _plain("Ändern")},
        {"type": "button", "action_id": REJECT, "text": _plain("Ablehnen"), "style": "danger"},
    ]
    return [
        *values,
        {
            "type": "actions",
            "block_id": "decision",
            "elements": [b | {"value": value} for b in buttons],
        },
        {
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": f"Begründung und Details: {link}"}],
        },
    ]


def _option(value: str, label: str) -> dict[str, Any]:
    return {"text": _plain(label), "value": value}


def _text_input(
    block: str, label: str, value: str, *, multiline: bool = False, optional: bool = False
) -> dict[str, Any]:
    element: dict[str, Any] = {
        "type": "plain_text_input",
        "action_id": "value",
        "multiline": multiline,
    }
    if value:
        element["initial_value"] = value
    return {
        "type": "input",
        "block_id": block,
        "label": _plain(label),
        "element": element,
        "optional": optional,
    }


def _select(block: str, label: str, options: list[tuple[str, str]], value: str) -> dict[str, Any]:
    choices = [_option(v, text) for v, text in options]
    element: dict[str, Any] = {"type": "static_select", "action_id": "value", "options": choices}
    initial = next((choice for choice in choices if choice["value"] == value), None)
    if initial is not None:
        element["initial_option"] = initial
    return {"type": "input", "block_id": block, "label": _plain(label), "element": element}


def change_inputs(approval: ApprovalInfo, assignees: list[str]) -> list[dict[str, Any]] | None:
    """Inputs for the proposed values; None if a value is too long for a Slack dialog."""
    args = {
        key: "" if value is None else str(value) for key, value in approval.proposed_args.items()
    }
    if any(len(value) > _INPUT_LIMIT for value in args.values()):
        return None
    match approval.action:
        case "create_ticket":
            return [
                _text_input("subject", "Betreff", args["subject"]),
                _text_input(
                    "description",
                    "Beschreibung",
                    args["description"],
                    multiline=True,
                    optional=True,
                ),
                _text_input("category", "Kategorie", args["category"]),
                _select("urgency", "Dringlichkeit", list(_URGENCY_OPTIONS), args["urgency"]),
                _text_input(
                    "contact_id", "Kontakt (leer = keiner)", args["contact_id"], optional=True
                ),
            ]
        case "comment_ticket":
            return [
                _text_input("ticket_id", "Ticket", args["ticket_id"]),
                _text_input("text", "Kommentar", args["text"], multiline=True),
            ]
        case "set_ticket_status":
            return [
                _text_input("ticket_id", "Ticket", args["ticket_id"]),
                _select("status", "Neuer Status", list(_STATUS_OPTIONS), args["status"]),
            ]
        case "assign_ticket":
            names = [(name, name) for name in assignees]
            return [
                _text_input("ticket_id", "Ticket", args["ticket_id"]),
                _select("assignee_name", "Zuständig", names, args["assignee_name"]),
            ]
    return None


def submitted_args(
    action: str, values: dict[str, Any], assignees: dict[str, str]
) -> dict[str, Any]:
    """The values of a submitted dialog in the format of the action. The server checks them."""

    def value(block: str) -> str | None:
        entry = values.get(block, {}).get("value", {})
        if entry.get("type") == "static_select":
            option = entry.get("selected_option") or {}
            return option.get("value")
        result = entry.get("value")
        return result if isinstance(result, str) else None

    match action:
        case "create_ticket":
            return {
                "subject": value("subject") or "",
                "description": value("description") or "",
                "category": value("category") or "",
                "urgency": value("urgency") or "",
                "contact_id": value("contact_id") or None,
            }
        case "comment_ticket":
            return {"ticket_id": value("ticket_id") or "", "text": value("text") or ""}
        case "set_ticket_status":
            return {"ticket_id": value("ticket_id") or "", "status": value("status") or ""}
        case "assign_ticket":
            name = value("assignee_name") or ""
            return {
                "ticket_id": value("ticket_id") or "",
                "assignee_name": name,
                "assignee_id": assignees.get(name, ""),
            }
    return {}


class SlackChannel:
    """Listeners of the Slack app and delivery of replies. Tests use it without Socket Mode."""

    def __init__(
        self,
        app: AsyncApp,
        settings: Settings,
        *,
        conversations: ConversationService,
        links: SlackLinks,
        auth: AuthService,
        approvals: ApprovalService,
        wake: Callable[[], None],
    ) -> None:
        self._app = app
        self._origin = settings.app_public_origin
        self._conversations = conversations
        self._links = links
        self._auth = auth
        self._approvals = approvals
        self._wake = wake
        self._paused_until = 0.0
        app.event("message")(self._on_message)
        app.action(APPROVE)(self._on_approve)
        app.action(REJECT)(self._on_reject)
        app.action(CHANGE)(self._on_change)
        app.view(CHANGE_VIEW)(self._on_change_submitted)
        app.action(_OPEN_SOURCE_ACTION)(self._on_open_source)

    @property
    def client(self) -> AsyncWebClient:
        return self._app.client

    # ----- people -------------------------------------------------------------------

    async def _decider(self, team: str, slack_user: str) -> tuple[Decider, str] | None:
        """The linked person with current rights, or None if not linked or not active."""
        user_id = await self._links.user_for(team, slack_user)
        if user_id is None:
            return None
        info = await self._auth.get_user_info(user_id)
        if info is None:
            return None
        decider = Decider(user_id=user_id, roles=frozenset(info.roles), areas=frozenset(info.areas))
        return decider, info.display_name

    async def _say(self, channel: str, thread: str, text: str) -> None:
        await self.client.chat_postMessage(
            channel=channel,
            thread_ts=thread,
            text=escape(reveal_hidden(text)),
            blocks=text_blocks(text),
        )

    # ----- direct messages ----------------------------------------------------------

    async def _on_message(self, body: dict[str, Any], event: dict[str, Any]) -> None:
        if event.get("channel_type") != "im" or event.get("subtype") or event.get("bot_id"):
            return
        team = str(body.get("team_id") or event.get("team") or "")
        slack_user, channel, ts = (
            str(event.get("user", "")),
            str(event.get("channel", "")),
            str(event.get("ts", "")),
        )
        if not (team and slack_user and channel and ts):
            return
        place = SlackPlace(team=team, channel=channel, thread=str(event.get("thread_ts") or ts))
        text = str(event.get("text") or "")
        command = _LINK_COMMAND.match(text)
        if command is not None:
            await self._link(place, slack_user, command.group(1))
            return
        person = await self._decider(team, slack_user)
        if person is None:
            await self._say(channel, place.thread, f"{AI_NOTICE}\n\n{_LINK_HINT}")
            return
        decider, _ = person
        if not _may_chat(decider):
            await self._say(channel, place.thread, "Mit deiner Rolle kannst du hier nicht chatten.")
            return
        await self._post(place, decider.user_id, text, ts)

    async def _link(self, place: SlackPlace, slack_user: str, code: str) -> None:
        user_id = await self._links.redeem(code, place.team, slack_user)
        if user_id is None:
            text = (
                "Der Code ist ungültig oder abgelaufen. Bitte in der Web-UI einen neuen erzeugen."
            )
        else:
            name = await self._auth.get_display_name(user_id)
            text = f"Dein Slack-Konto ist jetzt mit {name or 'deinem Konto'} verknüpft. {AI_NOTICE}"
        await self._say(place.channel, place.thread, text)

    async def _post(self, place: SlackPlace, owner_id: uuid.UUID, text: str, ts: str) -> None:
        request_id = uuid.uuid5(uuid.NAMESPACE_URL, f"slack:{place.team}:{place.channel}:{ts}")
        found = await self._conversations.find_by_ref(place.ref)
        if found is not None and found[1] != owner_id:
            await self._say(
                place.channel, place.thread, "Bitte schreib mir in einer eigenen Nachricht."
            )
            return
        try:
            if found is not None:
                await self._conversations.post(
                    owner_id=owner_id,
                    conversation_id=found[0],
                    request_id=request_id,
                    text=text,
                    external_ts=ts,
                )
            else:
                await self._conversations.start(
                    owner_id=owner_id,
                    request_id=request_id,
                    text=text,
                    channel="slack",
                    external_ref=place.ref,
                    external_ts=ts,
                )
        except ConversationBusyError:
            await self._say(
                place.channel,
                place.thread,
                "Ich arbeite noch an deiner letzten Nachricht. Bitte warte kurz.",
            )
        except InvalidMessageError:
            await self._say(
                place.channel,
                place.thread,
                "Die Nachricht ist leer, zu lang oder enthält ungültige Zeichen.",
            )
        except AccountNotActiveError:
            await self._say(place.channel, place.thread, "Dein Konto ist nicht aktiv.")
        except DailyLimitReachedError:
            await self._say(place.channel, place.thread, DAILY_LIMIT)
        except MessageConflictError, ConversationNotFoundError:
            log.warning("slack message not accepted")

    # ----- delivery -----------------------------------------------------------------

    async def deliver_once(self) -> int:
        """Send the replies that are not in Slack yet. At least once: after a crash, again.

        A rate limit or a server error of Slack pauses the delivery; the replies stay queued.
        """
        if time.monotonic() < self._paused_until:
            return 0
        sent = 0
        for outgoing in await self._conversations.undelivered("slack", _DELIVERY_BATCH):
            place = SlackPlace.parse(outgoing.external_ref)
            if place is None:
                await self._conversations.mark_delivered(outgoing.message_id, None)
                continue
            approval = await self._approval_for(outgoing)
            try:
                response = await self.client.chat_postMessage(
                    channel=place.channel,
                    thread_ts=place.thread,
                    text=escape(reveal_hidden(outgoing.text))[:_SECTION_LIMIT],
                    blocks=message_blocks(outgoing, approval, self._origin),
                )
            except SlackApiError as exc:
                pause = _retry_after(exc)
                if pause is not None:
                    log.warning("slack delivery paused seconds=%s", pause)
                    self._paused_until = time.monotonic() + pause
                    break
                # Slack refused the message itself; sending it again would not help.
                log.error("slack delivery refused error=%s", exc.response.get("error"))
                await self._conversations.mark_delivered(outgoing.message_id, None)
                continue
            await self._conversations.mark_delivered(
                outgoing.message_id, str(response.get("ts") or "")
            )
            sent += 1
        return sent

    async def _approval_for(self, outgoing: Outgoing) -> ApprovalInfo | None:
        """The approval as the owner may see it; None if the owner cannot decide about it."""
        if outgoing.kind != "proposal" or outgoing.approval_id is None:
            return None
        info = await self._auth.get_user_info(outgoing.owner_id)
        if info is None:
            return None
        decider = Decider(
            user_id=outgoing.owner_id, roles=frozenset(info.roles), areas=frozenset(info.areas)
        )
        try:
            approval = await self._approvals.get(outgoing.approval_id, decider)
        except ApprovalNotFoundError:
            return None
        return approval if _may_decide(approval, decider) else None

    # ----- decisions ----------------------------------------------------------------

    async def _on_approve(self, ack: AsyncAck, body: dict[str, Any]) -> None:
        await ack()
        await self._decide_by_button(body, "approve")

    async def _on_reject(self, ack: AsyncAck, body: dict[str, Any]) -> None:
        await ack()
        await self._decide_by_button(body, "reject")

    async def _decide_by_button(self, body: dict[str, Any], kind: str) -> None:
        team, slack_user, channel, message_ts = _click(body)
        target = _button_value(body)
        person = await self._decider(team, slack_user)
        if target is None or person is None:
            await self._ephemeral(
                channel, slack_user, "Keine Berechtigung. Ist dein Slack-Konto verknüpft?"
            )
            return
        decider, name = person
        approval_id, fingerprint = target
        decision = Decision(
            kind="approve" if kind == "approve" else "reject", fingerprint=fingerprint
        )
        error = await self._decide(approval_id, decider, decision)
        if error is not None:
            await self._ephemeral(channel, slack_user, error)
            return
        verb = "Freigegeben" if kind == "approve" else "Abgelehnt"
        await self._close_buttons(body, channel, message_ts, f"{verb} von {name} in Slack.")

    async def _decide(
        self, approval_id: uuid.UUID, decider: Decider, decision: Decision
    ) -> str | None:
        """None if the decision was stored, otherwise the reason for the person."""
        try:
            await self._approvals.decide(approval_id, decider, decision)
        except ApprovalNotFoundError, NotAllowedError:
            return "Keine Berechtigung für diese Freigabe."
        except ApprovalConflictError as exc:
            return _CONFLICTS.get(exc.code, "Die Entscheidung ist gerade nicht möglich.")
        except InvalidActionError as exc:
            return f"Ungültige Angaben: {', '.join(exc.fields)}."
        self._wake()
        return None

    async def _ephemeral(self, channel: str, slack_user: str, text: str) -> None:
        with contextlib.suppress(SlackApiError):
            await self.client.chat_postEphemeral(
                channel=channel, user=slack_user, text=escape(text)
            )

    async def _close_buttons(
        self, body: dict[str, Any], channel: str, message_ts: str, note: str
    ) -> None:
        """Replace the buttons of the message with who decided."""
        blocks = [
            b for b in (body.get("message") or {}).get("blocks", []) if b.get("type") != "actions"
        ]
        blocks.append({"type": "context", "elements": [_plain(note)]})
        with contextlib.suppress(SlackApiError):
            await self.client.chat_update(
                channel=channel, ts=message_ts, text=escape(note), blocks=blocks
            )

    @staticmethod
    async def _on_open_source(ack: AsyncAck) -> None:
        """A link button: Slack opens the page itself and only wants the click acknowledged."""
        await ack()

    async def _on_change(self, ack: AsyncAck, body: dict[str, Any]) -> None:
        await ack()
        team, slack_user, channel, message_ts = _click(body)
        target = _button_value(body)
        person = await self._decider(team, slack_user)
        if target is None or person is None:
            await self._ephemeral(
                channel, slack_user, "Keine Berechtigung. Ist dein Slack-Konto verknüpft?"
            )
            return
        decider, _ = person
        approval_id, fingerprint = target
        try:
            approval = await self._approvals.get(approval_id, decider)
        except ApprovalNotFoundError:
            await self._ephemeral(channel, slack_user, "Keine Berechtigung für diese Freigabe.")
            return
        policy = await self._approvals.current_policy()
        # The people of the approval's own ticket system (08.12.2026).
        inputs = change_inputs(approval, list(policy.assignees_for(approval.system)))
        if inputs is None or approval.fingerprint != fingerprint:
            text = "Diese Werte lassen sich hier nicht ändern. Bitte in der Web-UI ändern."
            await self._ephemeral(channel, slack_user, text)
            return
        metadata = {"a": str(approval_id), "f": fingerprint, "c": channel, "t": message_ts}
        view = {
            "type": "modal",
            "callback_id": CHANGE_VIEW,
            "private_metadata": json.dumps(metadata),
            "title": _plain("Vorschlag ändern"),
            "submit": _plain("Freigeben"),
            "close": _plain("Abbrechen"),
            "blocks": [
                {
                    "type": "context",
                    "elements": [
                        _plain(
                            f"Vorschlag: {describe(approval.action, approval.proposed_args)}"[
                                :2_000
                            ]
                        )
                    ],
                },
                *inputs,
            ],
        }
        with contextlib.suppress(SlackApiError):
            await self.client.views_open(trigger_id=body.get("trigger_id", ""), view=view)

    async def _on_change_submitted(
        self, ack: AsyncAck, body: dict[str, Any], view: dict[str, Any]
    ) -> None:
        team = str(
            (body.get("team") or {}).get("id") or (body.get("user") or {}).get("team_id") or ""
        )
        slack_user = str((body.get("user") or {}).get("id") or "")
        try:
            metadata = json.loads(view.get("private_metadata") or "{}")
            approval_id = uuid.UUID(str(metadata["a"]))
            fingerprint = str(metadata["f"])
        except ValueError, KeyError, TypeError:
            await ack(response_action="errors", errors={"ticket_id": "Ungültige Anfrage."})
            return
        person = await self._decider(team, slack_user)
        first_block = next(iter((view.get("state") or {}).get("values") or {"ticket_id": {}}))
        if person is None:
            await ack(response_action="errors", errors={first_block: "Keine Berechtigung."})
            return
        decider, name = person
        try:
            approval = await self._approvals.get(approval_id, decider)
        except ApprovalNotFoundError:
            await ack(response_action="errors", errors={first_block: "Keine Berechtigung."})
            return
        values = (view.get("state") or {}).get("values") or {}
        policy = await self._approvals.current_policy()
        args = submitted_args(approval.action, values, dict(policy.assignees_for(approval.system)))
        try:
            await self._approvals.decide(
                approval_id, decider, Decision(kind="change", fingerprint=fingerprint, args=args)
            )
        except InvalidActionError as exc:
            errors = {field: "Ungültiger Wert." for field in exc.fields if field in values}
            await ack(
                response_action="errors", errors=errors or {first_block: "Ungültige Angaben."}
            )
            return
        except ApprovalNotFoundError, NotAllowedError:
            await ack(response_action="errors", errors={first_block: "Keine Berechtigung."})
            return
        except ApprovalConflictError as exc:
            text = _CONFLICTS.get(exc.code, "Die Entscheidung ist gerade nicht möglich.")
            await ack(response_action="errors", errors={first_block: text})
            return
        await ack()
        self._wake()
        channel, message_ts = str(metadata.get("c") or ""), str(metadata.get("t") or "")
        if channel and message_ts:
            note = f"Mit geänderten Werten freigegeben von {name} in Slack."
            with contextlib.suppress(SlackApiError):
                await self.client.chat_update(
                    channel=channel,
                    ts=message_ts,
                    text=escape(note),
                    blocks=[{"type": "context", "elements": [_plain(note)]}],
                )


def _retry_after(error: SlackApiError) -> float | None:
    """Seconds to wait for a temporary error of Slack; None if Slack refused the message."""
    status = error.response.status_code
    if status == _RATE_LIMITED:
        header = error.response.headers.get("Retry-After") or error.response.headers.get(
            "retry-after"
        )
        try:
            return max(float(header), 1.0) if header is not None else _DEFAULT_PAUSE
        except ValueError:
            return _DEFAULT_PAUSE
    if status >= _SERVER_ERROR or error.response.get("error") in _TEMPORARY_ERRORS:
        return _DEFAULT_PAUSE
    return None


def _may_chat(decider: Decider) -> bool:
    """The same people as in the web chat (0026, 0031)."""
    return may_decide(CREATE_TICKET, decider)


def _may_decide(approval: ApprovalInfo, decider: Decider) -> bool:
    return approval.area in decider.areas and may_decide(approval.action, decider)


def _click(body: dict[str, Any]) -> tuple[str, str, str, str]:
    user = body.get("user") or {}
    team = str((body.get("team") or {}).get("id") or user.get("team_id") or "")
    container = body.get("container") or {}
    channel = str(container.get("channel_id") or (body.get("channel") or {}).get("id") or "")
    return team, str(user.get("id") or ""), channel, str(container.get("message_ts") or "")


def _button_value(body: dict[str, Any]) -> tuple[uuid.UUID, str] | None:
    try:
        (action,) = body.get("actions") or []
        value = json.loads(action["value"])
        return uuid.UUID(str(value["a"])), str(value["f"])
    except ValueError, KeyError, TypeError:
        return None


class SlackRuntime:
    """Connects to Slack in Socket Mode and sends replies; without tokens, Slack stays off."""

    def __init__(
        self,
        settings: Settings,
        conversations: ConversationService,
        links: SlackLinks,
        auth: AuthService,
        approvals: ApprovalService,
        *,
        wake: Callable[[], None],
        interval_seconds: float,
    ) -> None:
        self._settings = settings
        self._conversations = conversations
        self._links = links
        self._auth = auth
        self._approvals = approvals
        self._wake = wake
        self._interval_seconds = interval_seconds
        self._handler: AsyncSocketModeHandler | None = None
        self._connecting: asyncio.Task[None] | None = None
        self._task: asyncio.Task[None] | None = None

    @property
    def enabled(self) -> bool:
        return slack_tokens(self._settings) is not None

    async def start(self) -> None:
        tokens = slack_tokens(self._settings)
        if tokens is None:
            log.info("slack is off: no tokens")
            return
        bot_token, app_token = tokens
        app = AsyncApp(client=AsyncWebClient(token=bot_token))
        channel = SlackChannel(
            app,
            self._settings,
            conversations=self._conversations,
            links=self._links,
            auth=self._auth,
            approvals=self._approvals,
            wake=self._wake,
        )
        self._handler = AsyncSocketModeHandler(app, app_token)
        # Without a connection, the API still starts; the connection is tried again in the
        # background until it works. Sending replies does not need it.
        self._connecting = asyncio.create_task(self._connect_forever(self._handler))
        self._task = asyncio.create_task(self._deliver_forever(channel))

    async def _connect_forever(self, handler: AsyncSocketModeHandler) -> None:
        while True:
            try:
                # Bolt declares no types for these two methods.
                await handler.connect_async()  # type: ignore[no-untyped-call]
            except Exception as exc:  # Slack not reachable or token refused
                log.error("slack connection failed error=%s", type(exc).__name__)
                await asyncio.sleep(_RECONNECT_SECONDS)
            else:
                log.info("slack connected")
                return

    async def stop(self) -> None:
        for task in (self._connecting, self._task):
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        if self._handler is not None:
            with contextlib.suppress(Exception):
                await self._handler.close_async()  # type: ignore[no-untyped-call]

    async def _deliver_forever(self, channel: SlackChannel) -> None:
        while True:
            try:
                await channel.deliver_once()
            except Exception as exc:  # try again in the next round
                log.error("slack delivery failed error=%s", type(exc).__name__)
            await asyncio.sleep(self._interval_seconds)
