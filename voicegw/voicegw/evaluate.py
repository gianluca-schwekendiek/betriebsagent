"""Evaluation of the measurement calls against the limits of decision 0065.

Inputs; the two logs and the export stay on the server and never go into the repository:
- the log of voicegw (lines of voicegw.timing, times only),
- the log of api (lines "phone call ended session=… outcome=…" and "phone consent …"),
- the export of the caller (`export-person --phone …`), for the transcripts,
- the scripts (data/benchmark/telefon.json),
- the call sheet (voicegw/measurement/call_sheet.json).

Calls are matched to the sheet by the order in which they started. The output is a table of
numbers; it contains no transcript.

    python -m voicegw.evaluate --voicegw-log v.log --api-log a.log --export e.json \
        --scripts data/benchmark/telefon.json --sheet voicegw/measurement/call_sheet.json
"""

import argparse
import json
import math
import re
import statistics
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

# Limits of decision 0065.
ANSWER_P50_MS: Final = 2000
ANSWER_P95_MS: Final = 3000
VOICEGW_P50_MS: Final = 800
WER_MAX: Final = 0.10
NOT_CUT_OFF_MIN: Final = 0.90
BARGE_IN_MAX_MS: Final = 300
STABLE_CALLS: Final = 20
# The caller spoke within this time after a reply began: the reply cut the caller off.
CUT_OFF_WINDOW_MS: Final = 1000
# api answers with a hold line after its wait time (3.0 s by default).
HOLD_LINE_API_MS: Final = 2900

CONSENT_YES: Final = frozenset({"ja", "taste_1"})
_ENDED: Final = re.compile(r"phone call ended session=([A-Za-z0-9-]{1,64}) outcome=(\w+)")
_CONSENT: Final = re.compile(r"phone consent (given|not given) session=([A-Za-z0-9-]{1,64})")
_WORD: Final = re.compile(r"[a-zäöüß]+|\d+")


def percentile(values: Sequence[int], p: int) -> int | None:
    """Nearest-rank percentile, as in the benchmark (decision 0041); None without values."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def words(text: str) -> list[str]:
    """Lower case, without punctuation; letters and digits apart ("LD200" gives "ld", "200"),
    digit groups joined ("030 0000 4718" gives one word), so that both sides compare alike."""
    tokens = _WORD.findall(text.lower())
    joined: list[str] = []
    for token in tokens:
        if token.isdigit() and joined and joined[-1].isdigit():
            joined[-1] += token
        else:
            joined.append(token)
    return joined


def edit_distance(reference: Sequence[str], hypothesis: Sequence[str]) -> int:
    """Levenshtein distance on words: substitutions, deletions and insertions."""
    previous = list(range(len(hypothesis) + 1))
    for i, ref in enumerate(reference, start=1):
        current = [i]
        for j, hyp in enumerate(hypothesis, start=1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ref != hyp)))
        previous = current
    return previous[-1]


def word_error_rate(pairs: Iterable[tuple[str, str]]) -> float | None:
    """WER over all pairs (reference, transcript): errors divided by reference words."""
    errors = total = 0
    for reference, hypothesis in pairs:
        ref = words(reference)
        errors += edit_distance(ref, words(hypothesis))
        total += len(ref)
    return errors / total if total else None


@dataclass(slots=True)
class Call:
    session: str
    started: str
    turns: list[dict[str, Any]] = field(default_factory=list)
    barge_ins: list[dict[str, Any]] = field(default_factory=list)
    ended: bool = False


def _json_lines(lines: Iterable[str]) -> Iterable[dict[str, Any]]:
    """The JSON records in a log; prefixes such as `docker compose logs` adds are skipped."""
    for line in lines:
        start = line.find('{"session"')
        if start < 0:
            continue
        try:
            record = json.loads(line[start:])
        except ValueError:
            continue
        if isinstance(record, dict):
            yield record


def read_calls(lines: Iterable[str]) -> list[Call]:
    """The calls in the log of voicegw, in the order they started."""
    calls: dict[str, Call] = {}
    for record in _json_lines(lines):
        session, event = str(record.get("session")), record.get("event")
        if event == "call_start":
            calls[session] = Call(session=session, started=str(record.get("at")))
        elif session in calls:
            call = calls[session]
            if event == "turn":
                call.turns.append(record)
            elif event == "barge_in":
                call.barge_ins.append(record)
            elif event == "call_end":
                call.ended = True
    return sorted(calls.values(), key=lambda c: c.started)


def read_api_log(lines: Iterable[str]) -> tuple[dict[str, str], dict[str, bool]]:
    """Outcome and consent of each call, by session."""
    outcomes: dict[str, str] = {}
    consent: dict[str, bool] = {}
    for line in lines:
        if match := _ENDED.search(line):
            outcomes[match.group(1)] = match.group(2)
        elif match := _CONSENT.search(line):
            consent[match.group(2)] = match.group(1) == "given"
    return outcomes, consent


def transcripts(export: Mapping[str, Any]) -> dict[str, str]:
    """The first sentence of the caller in each exported call, by session."""
    result: dict[str, str] = {}
    for item in export.get("calls", []):
        call = item.get("call") or {}
        session = call.get("session_id")
        for conversation in item.get("conversations", []):
            texts = [m["text"] for m in conversation.get("messages", []) if m.get("role") == "user"]
            if session and texts:
                result.setdefault(str(session), str(texts[0]))
    return result


def _span(turn: Mapping[str, Any], start: str, end: str) -> int | None:
    a, b = turn.get(start), turn.get(end)
    return b - a if isinstance(a, int) and isinstance(b, int) else None


@dataclass(frozen=True, slots=True, kw_only=True)
class Result:
    name: str
    value: str
    limit: str
    passed: bool | None


NONE: Final = "-"


def _ms(value: float | None) -> str:
    return NONE if value is None else f"{value:,.0f} ms".replace(",", ".")


def _at_most(value: float | None, limit: float) -> bool | None:
    return None if value is None else value <= limit


def _latency(calls: Sequence[Call]) -> tuple[list[Result], int]:
    """Response times of the agent's answers; also how many answers there were."""
    answers = [t for c in calls for t in c.turns if t.get("answer") is True]
    total = [s for t in answers if (s := _span(t, "speech_end", "first_audible")) is not None]
    stt = [_span(t, "speech_end", "transcript") for t in answers]
    tts = [_span(t, "api_reply", "first_audible") for t in answers]
    own = [a + b for a, b in zip(stt, tts, strict=True) if a is not None and b is not None]
    api = [s for t in answers if (s := _span(t, "api_sent", "api_reply")) is not None]
    replies = [_span(t, "api_sent", "api_reply") for c in calls for t in c.turns]
    hold = sum(1 for s in replies if s is not None and s >= HOLD_LINE_API_MS)
    p50, p95, own50 = percentile(total, 50), percentile(total, 95), percentile(own, 50)
    results = [
        Result(
            name=f"Antwortzeit Median ({len(total)} Antworten)",
            value=_ms(p50),
            limit="≤ 2.000 ms",
            passed=_at_most(p50, ANSWER_P50_MS),
        ),
        Result(
            name="Antwortzeit p95",
            value=_ms(p95),
            limit="≤ 3.000 ms",
            passed=_at_most(p95, ANSWER_P95_MS),
        ),
        Result(
            name="Anteil voicegw Median",
            value=_ms(own50),
            limit="≤ 800 ms",
            passed=_at_most(own50, VOICEGW_P50_MS),
        ),
        Result(
            name="Anteil api Median (Info)",
            value=_ms(percentile(api, 50)),
            limit=NONE,
            passed=None,
        ),
        Result(name="Schritte mit Wartezeile (Info)", value=str(hold), limit=NONE, passed=None),
    ]
    return results, len(answers)


def _speech(
    calls: Sequence[Call],
    *,
    consent: Mapping[str, bool],
    spoken: Mapping[str, str],
    scripts: Mapping[str, str],
    sheet: Sequence[Mapping[str, Any]],
    answers: int,
) -> list[Result]:
    """Recognition, consent, turn taking and barge-in."""
    pairs: list[tuple[str, str]] = []
    consent_ok = consent_total = cut_off_notes = 0
    for call, entry in zip(calls, sheet, strict=False):
        expected_yes = entry.get("consent") in CONSENT_YES
        consent_total += 1
        consent_ok += consent.get(call.session, False) == expected_yes
        script = entry.get("script")
        if (
            expected_yes
            and isinstance(script, str)
            and script in scripts
            and call.session in spoken
        ):
            pairs.append((scripts[script], spoken[call.session]))
        cut_off_notes += bool(entry.get("cut_off"))
    wer = word_error_rate(pairs)
    barge = [b["flushed"] - b["speech_start"] for c in calls for b in c.barge_ins]
    cut_off = sum(
        1
        for c in calls
        for b in c.barge_ins
        if 0 <= b["speech_start"] - b["bot_started"] <= CUT_OFF_WINDOW_MS
    )
    not_cut_off = 1 - max(cut_off, cut_off_notes) / answers if answers else None
    barge50 = statistics.median(barge) if barge else None
    return [
        Result(
            name=f"WER ({len(pairs)} Sätze)",
            value=NONE if wer is None else f"{wer:.1%}".replace(".", ","),
            limit="≤ 10 %",
            passed=_at_most(wer, WER_MAX),
        ),
        Result(
            name="Einwilligung richtig erkannt",
            value=f"{consent_ok} von {consent_total}",
            limit="alle",
            passed=consent_total > 0 and consent_ok == consent_total,
        ),
        Result(
            name="Nicht ins Wort gefallen",
            value=NONE if not_cut_off is None else f"{not_cut_off:.0%}",
            limit="≥ 90 %",
            passed=None if not_cut_off is None else not_cut_off >= NOT_CUT_OFF_MIN,
        ),
        Result(
            name=f"Dazwischenreden stoppt ({len(barge)} mal), Median / Max",
            value=f"{_ms(barge50)} / {_ms(max(barge) if barge else None)}",
            limit="≤ 300 ms",
            passed=_at_most(max(barge) if barge else None, BARGE_IN_MAX_MS),
        ),
    ]


def _stability(
    calls: Sequence[Call], outcomes: Mapping[str, str], sheet: Sequence[Mapping[str, Any]]
) -> list[Result]:
    complete = [c for c in calls if c.ended and outcomes.get(c.session) not in {None, "error"}]
    handovers = [
        c for c, e in zip(calls, sheet, strict=False) if e.get("handover") and c.session in outcomes
    ]
    handed_over = sum(outcomes[c.session] == "transferred" for c in handovers)
    return [
        Result(
            name="Anrufe ohne Abbruch",
            value=f"{len(complete)} von {len(calls)}",
            limit="20 von 20",
            passed=len(calls) >= STABLE_CALLS and len(complete) == len(calls),
        ),
        Result(
            name="Übergaben verbunden",
            value=f"{handed_over} von {len(handovers)}",
            limit="alle",
            passed=bool(handovers) and handed_over == len(handovers),
        ),
    ]


def evaluate(
    calls: Sequence[Call],
    *,
    outcomes: Mapping[str, str],
    consent: Mapping[str, bool],
    spoken: Mapping[str, str],
    scripts: Mapping[str, str],
    sheet: Sequence[Mapping[str, Any]],
) -> list[Result]:
    latency, answers = _latency(calls)
    speech = _speech(
        calls, consent=consent, spoken=spoken, scripts=scripts, sheet=sheet, answers=answers
    )
    return latency + speech + _stability(calls, outcomes, sheet)


def table(results: Sequence[Result]) -> str:
    mark = {True: "erfüllt", False: "verfehlt", None: NONE}
    rows = ["| Kriterium | Wert | Grenze | Ergebnis |", "| --- | --- | --- | --- |"]
    rows += [f"| {r.name} | {r.value} | {r.limit} | {mark[r.passed]} |" for r in results]
    return "\n".join(rows)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("voicegw-log", "api-log", "export", "scripts", "sheet"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args(argv)
    calls = read_calls(args.voicegw_log.read_text(encoding="utf-8").splitlines())
    outcomes, consent = read_api_log(args.api_log.read_text(encoding="utf-8").splitlines())
    export = json.loads(args.export.read_text(encoding="utf-8"))
    scripts_raw = json.loads(args.scripts.read_text(encoding="utf-8"))
    scripts = {c["id"]: c["utterance"] for c in scripts_raw["calls"]}
    sheet = json.loads(args.sheet.read_text(encoding="utf-8"))["calls"]
    results = evaluate(
        calls,
        outcomes=outcomes,
        consent=consent,
        spoken=transcripts(export),
        scripts=scripts,
        sheet=sheet,
    )
    sys.stdout.write(table(results) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
