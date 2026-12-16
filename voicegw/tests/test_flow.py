import asyncio
from collections.abc import Callable

from voicegw.api import ApiError
from voicegw.flow import CallFlow
from voicegw.protocol import Action, Event, Hangup, Speak, Transfer
from voicegw.timing import TurnLog

SID = "0123456789abcdef0123456789abcdef"


class FakeApi:
    def __init__(self, answer: Callable[[Event], list[Action]]) -> None:
        self.events: list[Event] = []
        self._answer = answer

    async def send(self, event: Event) -> list[Action]:
        self.events.append(event)
        return self._answer(event)

    def types(self) -> list[str]:
        return [str(e["type"]) for e in self.events]


class FakeVoice:
    def __init__(self) -> None:
        self.spoken: list[tuple[str, bool]] = []
        self.stopped = False

    async def speak(self, text: str, *, interruptible: bool) -> None:
        self.spoken.append((text, interruptible))

    async def stop(self) -> None:
        self.stopped = True


class FakeTelephony:
    def __init__(self) -> None:
        self.hangups = 0
        self.handovers = 0

    async def hang_up(self) -> None:
        self.hangups += 1

    async def hand_over(self) -> None:
        self.handovers += 1


def _flow(
    answer: Callable[[Event], list[Action]],
) -> tuple[CallFlow, FakeApi, FakeVoice, FakeTelephony]:
    api, voice, telephony = FakeApi(answer), FakeVoice(), FakeTelephony()
    flow = CallFlow(
        SID,
        api=api,
        voice=voice,
        telephony=telephony,
        turn_log=TurnLog(SID, emit=lambda _line: None),
        handover_target="200",
    )
    return flow, api, voice, telephony


def _say(text: str, *, interruptible: bool = False, timeout: float | None = None) -> Speak:
    return Speak(text=text, interruptible=interruptible, input_timeout_seconds=timeout)


def test_a_call_with_consent_a_question_and_the_end() -> None:
    def answer(event: Event) -> list[Action]:
        match event["type"]:
            case "session_start":
                return [_say("Ansage", timeout=10)]
            case "user_speak" if event["text"] == "Ja":
                return [_say("Danke", timeout=10)]
            case "user_speak":
                return [_say("Antwort", interruptible=True, timeout=10)]
            case _:
                return []

    async def go() -> None:
        flow, api, voice, telephony = _flow(answer)
        await flow.start(caller="7001", callee="100")
        await flow.speech_finished()
        await flow.user_started()
        await flow.user_turn("Ja", barged_in=False)
        await flow.speech_finished()
        await flow.user_started()
        await flow.user_turn("Wann haben Sie geöffnet?", barged_in=False)
        await flow.caller_gone()
        assert api.types() == [
            "session_start",
            "assistant_speech_ended",
            "user_speak",
            "assistant_speech_ended",
            "user_speak",
            "session_end",
        ]
        assert api.events[0]["session"]["from_phone_number"] == "7001"
        assert voice.spoken == [("Ansage", False), ("Danke", False), ("Antwort", True)]
        assert voice.stopped
        assert telephony.hangups == 0

    asyncio.run(go())


def test_silence_after_a_question_is_reported() -> None:
    def answer(event: Event) -> list[Action]:
        return [_say("Frage", timeout=0.01)] if event["type"] == "session_start" else []

    async def go() -> None:
        flow, api, _, _ = _flow(answer)
        await flow.start(caller="7001", callee="100")
        await flow.speech_finished()
        await asyncio.sleep(0.05)
        assert api.types()[-1] == "user_input_timeout"

    asyncio.run(go())


def test_speaking_cancels_the_silence_timer() -> None:
    def answer(event: Event) -> list[Action]:
        return [_say("Frage", timeout=0.05)] if event["type"] == "session_start" else []

    async def go() -> None:
        flow, api, _, _ = _flow(answer)
        await flow.start(caller="7001", callee="100")
        await flow.speech_finished()
        await flow.user_started()
        await asyncio.sleep(0.1)
        assert "user_input_timeout" not in api.types()

    asyncio.run(go())


def test_a_transfer_waits_for_the_speech_and_only_to_the_handover_extension() -> None:
    def answer(event: Event) -> list[Action]:
        match event["type"]:
            case "session_start" if "transfer_failed_reason" in event:
                return [_say("Niemand erreichbar")]
            case "session_start":
                return [_say("Ich verbinde"), Transfer(target="200")]
            case _:
                return []

    async def go() -> None:
        flow, api, voice, telephony = _flow(answer)
        await flow.start(caller="7001", callee="100")
        assert telephony.handovers == 0  # still speaking
        await flow.speech_finished()
        assert telephony.handovers == 1
        assert flow.state == "transferring"
        await flow.handover_failed("no_answer")
        assert api.events[-1]["transfer_failed_reason"] == "no_answer"
        assert voice.spoken[-1] == ("Niemand erreichbar", False)

    asyncio.run(go())


def test_other_transfer_targets_are_refused() -> None:
    def answer(event: Event) -> list[Action]:
        if event["type"] == "session_start" and "transfer_failed_reason" not in event:
            return [Transfer(target="01511234567")]
        return []

    async def go() -> None:
        flow, api, _, telephony = _flow(answer)
        await flow.start(caller="7001", callee="100")
        assert telephony.handovers == 0
        assert api.events[-1]["transfer_failed_reason"] == "not_allowed"

    asyncio.run(go())


def test_hangup_after_the_goodbye() -> None:
    def answer(event: Event) -> list[Action]:
        if event["type"] == "session_start":
            return [_say("Auf Wiederhören")]
        return [Hangup()] if event["type"] == "assistant_speech_ended" else []

    async def go() -> None:
        flow, _, _, telephony = _flow(answer)
        await flow.start(caller="7001", callee="100")
        assert telephony.hangups == 0
        await flow.speech_finished()
        assert telephony.hangups == 1

    asyncio.run(go())


def test_dtmf_and_barge_in_reach_api() -> None:
    def answer(event: Event) -> list[Action]:
        return [_say("Antwort", interruptible=True)] if event["type"] == "dtmf_received" else []

    async def go() -> None:
        flow, api, _, _ = _flow(answer)
        await flow.dtmf("1")
        await flow.speech_interrupted()
        await flow.user_started()
        await flow.user_turn("Moment", barged_in=True)
        await flow.user_turn("   ", barged_in=False)  # nothing said: no event
        assert api.events[0]["digit"] == "1"
        assert api.events[-1]["barged_in"] is True
        assert api.types() == ["dtmf_received", "user_speak"]

    asyncio.run(go())


def test_api_failure_ends_the_call() -> None:
    def answer(_event: Event) -> list[Action]:
        raise ApiError("status 500")

    async def go() -> None:
        flow, _, voice, telephony = _flow(answer)
        await flow.start(caller="7001", callee="100")
        assert telephony.hangups == 1
        assert voice.spoken == []
        await flow.caller_gone()  # the session end is not delivered either, without error
        await flow.caller_gone()  # only once
        assert flow.state == "ended"

    asyncio.run(go())
