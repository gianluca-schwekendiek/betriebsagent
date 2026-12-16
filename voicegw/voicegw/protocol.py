"""The text protocol between voicegw and api: the events and actions of sipgate Flow (0038, 0065).

voicegw sends events as sipgate would and carries out the actions api answers with. Every event
names its call in `session.id`; api accepts letters, digits and "-" up to 64 characters.
"""

import logging
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

log = logging.getLogger("voicegw.protocol")

_SESSION_ID: Final = re.compile(r"[A-Za-z0-9-]{1,64}")

Event = dict[str, Any]


class InvalidActionError(Exception):
    """api answered with something that is not a list of actions for this call."""


def new_session_id() -> str:
    """A random id per call: it carries neither the caller's number nor the channel name."""
    return uuid.uuid4().hex


def _session(session_id: str, **fields: str) -> dict[str, str]:
    if not _SESSION_ID.fullmatch(session_id):
        msg = "invalid session id"
        raise ValueError(msg)
    return {"id": session_id, **fields}


def session_start(
    session_id: str, *, caller: str, callee: str, transfer_failed_reason: str | None = None
) -> Event:
    """The first event of a call; again after a failed handover, as sipgate does."""
    event: Event = {
        "type": "session_start",
        "session": _session(
            session_id, direction="in", from_phone_number=caller, to_phone_number=callee
        ),
    }
    if transfer_failed_reason is not None:
        event["transfer_failed_reason"] = transfer_failed_reason
    return event


def user_speak(session_id: str, text: str, *, barged_in: bool) -> Event:
    return {
        "type": "user_speak",
        "session": _session(session_id),
        "text": text,
        "barged_in": barged_in,
    }


def dtmf_received(session_id: str, digit: str) -> Event:
    return {"type": "dtmf_received", "session": _session(session_id), "digit": digit}


def user_input_timeout(session_id: str) -> Event:
    return {"type": "user_input_timeout", "session": _session(session_id)}


def assistant_speech_ended(session_id: str) -> Event:
    return {"type": "assistant_speech_ended", "session": _session(session_id)}


def session_end(session_id: str) -> Event:
    return {"type": "session_end", "session": _session(session_id)}


@dataclass(frozen=True, slots=True, kw_only=True)
class Speak:
    """Say `text`. `interruptible`: the caller may speak into it. `input_timeout_seconds`: api
    expects an answer and wants to hear about silence after that long."""

    text: str
    interruptible: bool
    input_timeout_seconds: float | None


@dataclass(frozen=True, slots=True, kw_only=True)
class Transfer:
    """Hand the caller over; `target` is the number api has configured."""

    target: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Hangup:
    pass


Action = Speak | Transfer | Hangup


def _speak(item: Mapping[str, Any]) -> Speak:
    text = item.get("text")
    if not isinstance(text, str):
        raise InvalidActionError
    barge_in = item.get("barge_in")
    strategy = barge_in.get("strategy") if isinstance(barge_in, Mapping) else None
    timeout = item.get("user_input_timeout_seconds")
    seconds: float | None = None
    if isinstance(timeout, int | float) and not isinstance(timeout, bool) and timeout > 0:
        seconds = float(timeout)
    return Speak(
        text=text,
        interruptible=strategy not in (None, "none"),
        input_timeout_seconds=seconds,
    )


def parse_actions(payload: object, session_id: str) -> list[Action]:
    """The actions in api's answer, in order. Actions of sipgate that have no meaning here
    (`configure_transcription`) and unknown ones are left out; only their type is logged."""
    if not isinstance(payload, list):
        raise InvalidActionError
    actions: list[Action] = []
    for item in payload:
        if not isinstance(item, Mapping) or item.get("session_id") != session_id:
            raise InvalidActionError
        match item.get("type"):
            case "speak":
                actions.append(_speak(item))
            case "transfer":
                target = item.get("target_phone_number")
                if not isinstance(target, str) or not target:
                    raise InvalidActionError
                actions.append(Transfer(target=target))
            case "hangup":
                actions.append(Hangup())
            case "configure_transcription":
                pass
            case other:
                log.warning("unknown action type=%s", str(other)[:32])
    return actions
