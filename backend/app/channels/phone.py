"""Calls over sipgate Flow (decision 0038). sipgate turns speech into text and back; this module
only sees text events and answers with actions.

A call follows a fixed course in the code, without a model until the caller agrees:
1. Announcement in the order greeting, AI notice, privacy notice, consent question.
2. Yes (said, or key 1) starts the conversation; no, or no clear answer after one repeat, hands
   the caller over to a person. Before the yes, nothing is stored but the state of the call.
3. Every sentence of the caller becomes a case, as in the chat. If its answer is not there within
   the wait time, the caller hears a hold line, and the next one after it has been spoken; after
   the last hold line, a person takes over.
4. A handover is a transfer to the configured number; without one, or if it fails, the caller
   hears where to get help and the call ends.

The state lives in the database, so a call survives a restart of api. Events of one call are
handled one after the other: each locks its row. What callers say is data, never an instruction.
"""

import asyncio
import contextlib
import hashlib
import hmac
import logging
import re
import time
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Literal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.approvals.interface import ApprovalService
from app.channels.models import PhoneCall
from app.channels.service import ConversationService
from app.channels.speech import phone_reply_for
from app.channels.types import Channel, ConversationBusyError, InvalidMessageError
from app.core.db import Database, day_start
from app.core.settings import CurrentSettings, SecretNotFoundError, Settings
from app.workflows.interface import CaseService

log = logging.getLogger("app.channels.phone")

WEBHOOK_TOKEN: Final = "sipgate_webhook_token"  # noqa: S105
HMAC_KEY: Final = "phone_number_hmac_key"
PHONE_CHANNELS: Final[tuple[Channel, ...]] = ("phone",)
# A caller's silence after a question, before sipgate reports it.
INPUT_TIMEOUT_SECONDS: Final = 10
# How long sipgate tries to reach the person before the caller comes back.
TRANSFER_TIMEOUT_SECONDS: Final = 30
_POLL_SECONDS: Final = 0.25
_REMEMBERED_CALLERS: Final = 1_000
_SESSION_ID: Final = re.compile(r"[A-Za-z0-9-]{1,64}")
_DIGITS: Final = re.compile(r"\D")
_MIN_NUMBER_DIGITS: Final = 3
_WORD: Final = re.compile(r"[a-zäöüß]+")
_FEW_WORDS: Final = 4

AFTER_CONSENT: Final = "Danke. Wie kann ich Ihnen helfen?"
CONSENT_AGAIN: Final = (
    "Das habe ich nicht verstanden. Darf ich unser Gespräch als Text speichern? Sagen Sie bitte "
    "Ja oder Nein, oder drücken Sie die 1 für Ja oder die 2 für Nein."
)
NO_CONSENT: Final = "In Ordnung, dann speichere ich nichts."
TRANSFER: Final = "Ich verbinde Sie mit einem Mitarbeiter. Bitte bleiben Sie dran."
NO_TRANSFER: Final = (
    "Leider kann ich Sie gerade mit niemandem verbinden. Bitte rufen Sie später noch einmal an. "
    "Auf Wiederhören."
)
TRANSFER_FAILED: Final = (
    "Leider ist gerade niemand erreichbar. Bitte rufen Sie später noch einmal an. Auf Wiederhören."
)
HOLD_LINES: Final = (
    "Einen Moment bitte, ich sehe nach.",
    "Ich suche noch, einen Moment bitte.",
    "Gleich habe ich es, einen Moment noch.",
)
STILL_WORKING: Final = "Einen Moment bitte, ich bin noch bei Ihrer letzten Frage."
TOO_LONG: Final = "Das dauert leider zu lange."
NOT_UNDERSTOOD: Final = "Das habe ich leider nicht verstanden. Was kann ich für Sie tun?"
QUESTION_LIMIT: Final = "Für weitere Fragen verbinde ich Sie gern weiter."
SILENCE: Final = "Sind Sie noch da? Wie kann ich Ihnen helfen?"
GOODBYE: Final = "Ich beende das Gespräch jetzt. Auf Wiederhören."
CALL_LIMIT: Final = (
    "Über diese Nummer sind heute keine weiteren Gespräche mit dem Assistenten möglich."
)

Consent = Literal["yes", "no", "unclear"]
_YES: Final = frozenset(
    {"ja", "jawohl", "jo", "jep", "einverstanden", "okay", "ok", "gerne", "gern", "klar",
     "natürlich", "sicher", "genau", "passt"}
)  # fmt: skip
# Any of these words takes away a yes: "Ja, aber speichern Sie nichts" is no consent.
_NO: Final = frozenset(
    {"nein", "nö", "nee", "ne", "nicht", "nichts", "kein", "keine", "keinen", "keinem", "keiner",
     "keines", "keinesfalls", "keineswegs", "nie", "niemals", "ohne"}
)  # fmt: skip
_NO_FIRST: Final = frozenset({"nein", "nö", "nee", "ne", "niemals", "keinesfalls"})
# A yes with a reservation is asked again.
_HEDGE: Final = frozenset({"aber", "vielleicht", "eventuell", "weiß", "kommt"})
# National numbers are taken as German ones: sipgate is a German provider (Annahme, 0038).
_COUNTRY: Final = "49"


class InvalidPhoneEventError(Exception):
    """The request is not an event of sipgate Flow as documented."""


def greeting(settings: Settings) -> str:
    """Greeting and AI notice: the start of every call (CLAUDE.md)."""
    return (
        f"Guten Tag, hier ist {settings.phone_company_name}. "
        "Sie sprechen mit einem KI-Assistenten, nicht mit einem Menschen."
    )


def announcement(settings: Settings) -> str:
    """Greeting, AI notice, privacy notice, consent question: in this order (CLAUDE.md)."""
    return (
        f"{greeting(settings)} "
        f"{settings.phone_privacy_reference.strip()} "
        "Damit ich Ihnen helfen kann, speichern wir unser Gespräch als Text, ohne Tonaufnahme. "
        "Sind Sie damit einverstanden? Sagen Sie bitte Ja oder Nein, oder drücken Sie die 1 für "
        "Ja oder die 2 für Nein."
    )


def consent_of(text: str) -> Consent:
    """Yes or no in the caller's words, decided by the code. Anything unclear counts as unclear;
    without a clear yes, nothing is stored."""
    words = _WORD.findall(text.lower().replace("warum nicht", "ja"))
    if not words or text.strip().endswith("?"):
        return "unclear"
    no = any(word in _NO for word in words)
    yes = any(word in _YES for word in words)
    hedge = any(word in _HEDGE for word in words)
    few = len(words) <= _FEW_WORDS
    if words[0] in _NO_FIRST or (no and (few or hedge)):
        return "no"
    if yes and not (no or hedge) and (words[0] in _YES or few):
        return "yes"
    return "unclear"


def consent_of_digit(digit: str) -> Consent:
    if digit == "1":
        return "yes"
    if digit == "2":
        return "no"
    return "unclear"


def normalized_number(number: str) -> str:
    """The digits of a number in E.164 without "+", whichever way it was written: "+49 151 …",
    "0049 151 …", "0151 …" and "+49 (0)151 …" give the same digits."""
    digits = _DIGITS.sub("", number.replace("(0)", ""))
    if digits.startswith("00"):
        return digits[2:]
    if digits.startswith("0"):
        return _COUNTRY + digits[1:]
    return digits


def caller_hmac(key: bytes, number: str) -> str | None:
    """The caller's number as an HMAC: the same number gives the same value, the value never
    gives the number. None for suppressed or unknown numbers."""
    digits = normalized_number(number)
    if len(digits) < _MIN_NUMBER_DIGITS:
        return None
    return hmac.new(key, digits.encode("ascii"), hashlib.sha256).hexdigest()


def webhook_token(settings: Settings) -> str | None:
    """The shared secret of the webhook, read for every request; None: the endpoint is off."""
    try:
        return settings.read_phone_secret(WEBHOOK_TOKEN).get_secret_value()
    except SecretNotFoundError:
        return None


def token_matches(expected: str, sent: str | None) -> bool:
    return sent is not None and hmac.compare_digest(expected.encode(), sent.encode())


@dataclass(frozen=True, slots=True, kw_only=True)
class PhoneEvent:
    """The parts of a sipgate event the code uses; unknown fields are ignored."""

    type: str
    session_id: str
    text: str = ""
    digit: str = ""
    caller: str = ""
    transfer_failed_reason: str | None = None
    error_code: str = ""
    error_severity: str = ""
    error_action: str = ""


def _text(payload: Mapping[str, Any], name: str) -> str:
    value = payload.get(name)
    return value if isinstance(value, str) else ""


def parse_event(payload: object) -> PhoneEvent:
    if not isinstance(payload, Mapping):
        raise InvalidPhoneEventError
    kind, session = payload.get("type"), payload.get("session")
    if not isinstance(kind, str) or not isinstance(session, Mapping):
        raise InvalidPhoneEventError
    session_id = session.get("id")
    if not isinstance(session_id, str) or not _SESSION_ID.fullmatch(session_id):
        raise InvalidPhoneEventError
    reason = payload.get("transfer_failed_reason")
    return PhoneEvent(
        type=kind,
        session_id=session_id,
        text=_text(payload, "text"),
        digit=_text(payload, "digit"),
        caller=_text(session, "from_phone_number"),
        transfer_failed_reason=reason if isinstance(reason, str) else None,
        error_code=_text(payload, "code"),
        error_severity=_text(payload, "severity"),
        error_action=_text(payload, "action_type"),
    )


def _without_account(_owner_id: uuid.UUID) -> contextlib.AbstractAsyncContextManager[None]:
    """Callers have no account; their conversation belongs to a pseudonym of the call."""
    return contextlib.nullcontext()


def phone_conversations(
    db: Database,
    settings: Settings,
    cases: CaseService,
    approvals: ApprovalService,
    *,
    wake: Callable[[], None],
    current: CurrentSettings | None = None,
) -> ConversationService:
    """The conversations of calls: task phone, the announcement as notice, spoken replies."""
    return ConversationService(
        db,
        settings,
        cases,
        approvals,
        wake=wake,
        keep_account=_without_account,
        task="phone",
        notice=announcement(settings),
        render=phone_reply_for,
        channels=PHONE_CHANNELS,
        current=current,
    )


Actions = list[dict[str, Any]]


class PhoneCalls:
    """Answers the events of sipgate Flow. `handle` returns the actions, or None for no action."""

    def __init__(
        self,
        db: Database,
        settings: Settings,
        conversations: ConversationService,
        hmac_key: bytes,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._db = db
        self._settings = settings
        self._conversations = conversations
        self._hmac_key = hmac_key
        self._sleep = sleep
        self._clock = clock
        # The caller's number arrives only with the first event. Its HMAC is kept in memory until
        # the caller agrees, and stored only then.
        self._callers: OrderedDict[str, str | None] = OrderedDict()

    # ----- actions --------------------------------------------------------------------

    def _speak(
        self, session_id: str, text: str, *, interruptible: bool = False, answer: bool = False
    ) -> dict[str, Any]:
        """`interruptible`: the caller may speak into it. `answer`: the caller is expected to
        answer, and sipgate reports silence."""
        settings = self._settings
        action: dict[str, Any] = {
            "type": "speak",
            "session_id": session_id,
            "text": text,
            "tts": {
                "provider": settings.phone_tts_provider,
                "voice": settings.phone_tts_voice,
                "language": settings.phone_tts_language,
            },
            "barge_in": {"strategy": "minimum_characters" if interruptible else "none"},
        }
        if answer:
            action["user_input_timeout_seconds"] = INPUT_TIMEOUT_SECONDS
        return action

    def _transfer(self, session_id: str) -> dict[str, Any]:
        settings = self._settings
        return {
            "type": "transfer",
            "session_id": session_id,
            "target_phone_number": settings.phone_transfer_number,
            "caller_id_name": settings.phone_caller_id_name,
            "caller_id_number": settings.phone_caller_id_number,
            "timeout": TRANSFER_TIMEOUT_SECONDS,
        }

    def _hand_over(self, call: PhoneCall, before: str, outcome: str) -> Actions:
        """Say why, then transfer once the line has been spoken; without a number, say goodbye."""
        call.outcome = outcome
        if self._settings.phone_transfer_number:
            call.state = "transfer"
            text = f"{before} {TRANSFER}".strip()
        else:
            call.state = "closing"
            text = f"{before} {NO_TRANSFER}".strip()
        return [self._speak(call.session_id, text)]

    # ----- events ---------------------------------------------------------------------

    async def handle(self, payload: object) -> Actions | None:
        """Raises InvalidPhoneEventError for anything that is not a documented event."""
        event = parse_event(payload)
        if event.type == "session_start" and event.transfer_failed_reason is not None:
            return await self._transfer_failed(event)
        handlers: dict[str, Callable[[PhoneEvent], Awaitable[Actions | None]]] = {
            "session_start": self._start,
            "user_speak": self._spoken,
            "dtmf_received": self._key,
            "user_input_timeout": self._silence,
            "assistant_speech_ended": self._speech_ended,
            "session_end": self._end,
            "error": self._error,
        }
        handler = handlers.get(event.type)
        return await handler(event) if handler is not None else None

    async def _key(self, event: PhoneEvent) -> Actions | None:
        return await self._in_state(event, consent=consent_of_digit(event.digit))

    async def _silence(self, event: PhoneEvent) -> Actions | None:
        return await self._in_state(event, consent="unclear", silence=True)

    @contextlib.asynccontextmanager
    async def _locked(
        self, session_id: str
    ) -> AsyncIterator[tuple[AsyncSession, PhoneCall | None]]:
        """The call's row, locked until the end of the transaction."""
        async with self._db.transaction() as s:
            yield s, await s.get(PhoneCall, session_id, with_for_update=True)

    async def _start(self, event: PhoneEvent) -> Actions | None:
        sid = event.session_id
        async with self._db.transaction() as s:
            created = await s.scalar(
                insert(PhoneCall)
                .values(session_id=sid, state="consent")
                .on_conflict_do_nothing()
                .returning(PhoneCall.session_id)
            )
            if created is None:
                call = await s.get(PhoneCall, sid)
                if call is None or call.state != "consent":
                    return None  # a repeated start of a call that is already further on
        number = caller_hmac(self._hmac_key, event.caller)
        self._remember(sid, number)
        log.info("phone call started session=%s", sid)
        if number is not None and await self._calls_reached_limit(number):
            # Greeting and AI notice, then a person, without the assistant (decision 0064).
            self._callers.pop(sid, None)
            log.info("phone call over the daily limit of the number session=%s", sid)
            async with self._db.transaction() as s:
                call = await s.get_one(PhoneCall, sid)
                return self._hand_over(
                    call, f"{greeting(self._settings)} {CALL_LIMIT}", "call_limit"
                )
        configure = {
            "type": "configure_transcription",
            "session_id": sid,
            "provider": self._settings.phone_stt_provider,
            "languages": [self._settings.phone_stt_language],
        }
        return [configure, self._speak(sid, announcement(self._settings), answer=True)]

    async def _calls_reached_limit(self, number: str) -> bool:
        """Calls with consent from this number today, against the daily limit (decision 0064)."""
        limit = self._settings.phone_calls_per_number_day
        if limit is None:
            return False
        async with self._db.transaction() as s:
            count = await s.scalar(
                select(func.count())
                .select_from(PhoneCall)
                .where(PhoneCall.caller_hmac == number, PhoneCall.created_at >= day_start())
            )
        return (count or 0) >= limit

    def _remember(self, session_id: str, value: str | None) -> None:
        self._callers[session_id] = value
        while len(self._callers) > _REMEMBERED_CALLERS:
            self._callers.popitem(last=False)

    def _consent(self, call: PhoneCall, consent: Consent) -> Actions:
        sid = call.session_id
        if consent == "yes":
            call.state = "talking"
            call.retries = 0
            call.owner_id = uuid.uuid4()
            call.caller_hmac = self._callers.pop(sid, None)
            log.info("phone consent given session=%s", sid)
            return [self._speak(sid, AFTER_CONSENT, answer=True)]
        if consent == "unclear" and call.retries < 1:
            call.retries += 1
            return [self._speak(sid, CONSENT_AGAIN, answer=True)]
        self._callers.pop(sid, None)
        log.info("phone consent not given session=%s", sid)
        return self._hand_over(call, NO_CONSENT, "no_consent")

    async def _in_state(
        self, event: PhoneEvent, *, consent: Consent, silence: bool = False
    ) -> Actions | None:
        """A key or silence: it counts while the consent is asked, and silence while talking."""
        async with self._locked(event.session_id) as (_, call):
            if call is None:
                return None
            if call.state == "consent":
                return self._consent(call, consent)
            if silence and call.state == "talking":
                if call.retries < 1:
                    call.retries += 1
                    return [self._speak(call.session_id, SILENCE, answer=True)]
                call.state, call.outcome = "closing", "silence"
                return [self._speak(call.session_id, GOODBYE)]
            return None

    async def _spoken(self, event: PhoneEvent) -> Actions | None:
        sid, started = event.session_id, self._clock()
        async with self._locked(sid) as (_, call):
            step = self._next_step(call, event.text) if call is not None else None
        if not isinstance(step, _Question):
            return step
        try:
            conversation_id, message_id = await self._post(sid, step, event.text)
        except InvalidMessageError, ConversationBusyError:
            return await self._back_to_talking(sid, NOT_UNDERSTOOD)
        except Exception as exc:  # the caller is not left alone
            log.error("phone message failed session=%s error=%s", sid, type(exc).__name__)
            return await self._give_up(sid, "error")
        async with self._locked(sid) as (_, call):
            if call is not None:
                call.conversation_id, call.pending_message_id = conversation_id, message_id
        return await self._answer_or_hold(sid, started)

    def _next_step(self, call: PhoneCall, text: str) -> Actions | _Question | None:
        """What the caller's sentence means in the state of the call."""
        match call.state:
            case "consent":
                return self._consent(call, consent_of(text))
            case "waiting":
                # One question at a time: the caller waits for the open answer.
                return self._hold(call, STILL_WORKING)
            case "talking" if text.strip() and call.owner_id is not None:
                if call.questions >= self._settings.phone_questions_max:
                    return self._hand_over(call, QUESTION_LIMIT, "question_limit")
                call.state, call.questions = "waiting", call.questions + 1
                call.hold_lines, call.retries = 0, 0
                return _Question(
                    owner_id=call.owner_id,
                    conversation_id=call.conversation_id,
                    number=call.questions,
                )
            case _:
                return None

    async def _post(
        self, session_id: str, question: _Question, text: str
    ) -> tuple[uuid.UUID, uuid.UUID]:
        """Store the sentence and start its case; the same sentence number never adds a second."""
        owner_id = question.owner_id
        request_id = uuid.uuid5(owner_id, f"{session_id}:{question.number}")
        if question.conversation_id is None:
            info = await self._conversations.start(
                owner_id=owner_id,
                request_id=request_id,
                text=text,
                channel="phone",
                external_ref=f"sipgate:{session_id}",
            )
            # The announcement was spoken at the start of the call.
            for message in info.messages:
                if message.kind == "notice":
                    await self._conversations.mark_delivered(message.id, None)
        else:
            info = await self._conversations.post(
                owner_id=owner_id,
                conversation_id=question.conversation_id,
                request_id=request_id,
                text=text,
            )
        return info.id, uuid.uuid5(owner_id, f"message:{request_id}")

    async def _answer_or_hold(self, session_id: str, started: float) -> Actions:
        """Wait for the answer, counted from the arrival of the event: sipgate waits about 5 s."""
        deadline = started + self._settings.phone_wait_seconds
        while True:
            actions = await self._deliver(session_id)
            if actions is not None:
                return actions
            if self._clock() >= deadline:
                break
            await self._sleep(_POLL_SECONDS)
        async with self._locked(session_id) as (_, call):
            if call is None or call.state != "waiting":
                return []
            return self._hold(call, HOLD_LINES[call.hold_lines % len(HOLD_LINES)])

    def _hold(self, call: PhoneCall, line: str) -> Actions:
        if call.hold_lines >= self._settings.phone_hold_lines_max:
            return self._hand_over(call, TOO_LONG, "hold_limit")
        call.hold_lines += 1
        return [self._speak(call.session_id, line)]

    async def _deliver(self, session_id: str) -> Actions | None:
        """The replies of the open question, once each; None while there is none yet.

        Replies to earlier questions, such as the result of an approval, are not spoken.
        """
        async with self._db.transaction() as s:
            call = await s.get(PhoneCall, session_id)
            if call is None or call.state != "waiting":
                return []
            conversation_id, pending = call.conversation_id, call.pending_message_id
        if conversation_id is None or pending is None:
            return []  # the question is still being stored, or was lost in a crash
        # Without the lock: writing the replies can take a moment.
        await self._conversations.follow_conversation(conversation_id)
        async with self._locked(session_id) as (_, call):
            if call is None or call.state != "waiting" or call.pending_message_id != pending:
                return []
            replies = await self._conversations.undelivered_replies(pending)
            if not replies:
                return None
            for reply in replies:
                await self._conversations.mark_delivered(reply.message_id, None)
            call.pending_message_id = None
            spoken = " ".join(reply.text for reply in replies if reply.kind != "handover")
            if any(reply.kind == "handover" for reply in replies):
                return self._hand_over(call, spoken, "agent_handover")
            call.state, call.hold_lines, call.retries = "talking", 0, 0
            return [self._speak(session_id, spoken, interruptible=True, answer=True)]

    async def _back_to_talking(self, session_id: str, line: str) -> Actions:
        async with self._locked(session_id) as (_, call):
            if call is None or call.state != "waiting":
                return []
            call.state, call.questions = "talking", max(call.questions - 1, 0)
            return [self._speak(session_id, line, answer=True)]

    async def _give_up(self, session_id: str, outcome: str) -> Actions:
        async with self._locked(session_id) as (_, call):
            if call is None or call.state in {"transferring", "ended"}:
                return []
            return self._hand_over(call, "", outcome)

    async def _speech_ended(self, event: PhoneEvent) -> Actions | None:
        sid, started = event.session_id, self._clock()
        async with self._locked(sid) as (_, call):
            if call is None:
                return None
            match call.state:
                case "transfer":
                    call.state = "transferring"
                    log.info("phone transfer session=%s", sid)
                    return [self._transfer(sid)]
                case "closing":
                    return [{"type": "hangup", "session_id": sid}]
                case "waiting" if call.hold_lines > 0:
                    # A hold line has been spoken: look again for the answer.
                    pass
                case _:
                    return None
        return await self._answer_or_hold(sid, started)

    async def _transfer_failed(self, event: PhoneEvent) -> Actions | None:
        async with self._locked(event.session_id) as (_, call):
            if call is None:
                return None
            log.info(
                "phone transfer failed session=%s reason=%s",
                event.session_id,
                event.transfer_failed_reason,
            )
            call.state, call.outcome = "closing", "transfer_failed"
            return [self._speak(call.session_id, TRANSFER_FAILED)]

    async def _error(self, event: PhoneEvent) -> Actions | None:
        log.warning(
            "phone error session=%s code=%s severity=%s action=%s",
            event.session_id,
            event.error_code[:64],
            event.error_severity[:16],
            event.error_action[:32],
        )
        if event.error_action != "transfer" or event.error_severity != "error":
            return None
        async with self._locked(event.session_id) as (_, call):
            if call is None or call.state == "ended":
                return None
            call.state, call.outcome = "closing", "transfer_failed"
            return [self._speak(call.session_id, TRANSFER_FAILED)]

    async def _end(self, event: PhoneEvent) -> Actions | None:
        """sipgate allows no action after the end of a call."""
        self._callers.pop(event.session_id, None)
        async with self._locked(event.session_id) as (s, call):
            if call is None:
                return None
            if call.state == "transferring":
                call.outcome = "transferred"
            elif call.outcome is None:
                call.outcome = "caller_hung_up"
            call.state = "ended"
            call.ended_at = await _now(s)
            log.info("phone call ended session=%s outcome=%s", event.session_id, call.outcome)
            return None


@dataclass(frozen=True, slots=True, kw_only=True)
class _Question:
    """A caller's sentence that becomes a case: whose, in which conversation, which number."""

    owner_id: uuid.UUID
    conversation_id: uuid.UUID | None
    number: int


async def _now(session: AsyncSession) -> datetime:
    now: datetime = (await session.execute(select(func.clock_timestamp()))).scalar_one()
    return now
