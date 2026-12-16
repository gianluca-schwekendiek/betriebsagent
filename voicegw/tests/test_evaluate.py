import json
from pathlib import Path

import pytest

from voicegw.evaluate import (
    Call,
    edit_distance,
    evaluate,
    main,
    percentile,
    read_api_log,
    read_calls,
    transcripts,
    word_error_rate,
    words,
)

ROOT = Path(__file__).resolve().parents[2]


def test_percentile_is_the_nearest_rank() -> None:
    assert percentile([], 50) is None
    assert percentile([5, 1, 3], 50) == 3
    assert percentile(list(range(1, 21)), 95) == 19


def test_words_compare_alike() -> None:
    assert words("Für den Drucker LD200, bitte!") == ["für", "den", "drucker", "ld", "200", "bitte"]
    assert words("Meine Nummer ist 030 0000 4718.") == ["meine", "nummer", "ist", "03000004718"]


def test_word_error_rate() -> None:
    assert edit_distance(["a", "b", "c"], ["a", "x", "c", "d"]) == 2
    assert word_error_rate([]) is None
    assert word_error_rate([("Ja, gerne.", "ja gerne")]) == 0
    assert word_error_rate([("eins zwei drei vier", "eins zwei vier")]) == pytest.approx(0.25)


def _turn(**marks: int | bool) -> str:
    return json.dumps({"session": "s1", "event": "turn", "turn": 1, "kind": "speech", **marks})


def test_reads_the_logs() -> None:
    log = [
        'voicegw-1  | {"session":"s2","event":"call_start","at":"2026-12-17T10:01:00+00:00"}',
        '{"session":"s1","event":"call_start","at":"2026-12-17T10:00:00+00:00"}',
        "voicegw-1  | " + _turn(answer=True, speech_end=10, first_audible=1500),
        '{"session":"s1","event":"barge_in","bot_started":1500,"speech_start":3000,"flushed":3200}',
        '{"session":"s1","event":"call_end","duration":9000}',
        "some other line",
    ]
    calls = read_calls(log)
    assert [c.session for c in calls] == ["s1", "s2"]
    assert calls[0].ended
    assert (len(calls[0].turns), len(calls[0].barge_ins)) == (1, 1)
    outcomes, consent = read_api_log(
        [
            "INFO phone consent given session=s1",
            "INFO phone consent not given session=s2",
            "INFO phone call ended session=s1 outcome=transferred",
        ]
    )
    assert outcomes == {"s1": "transferred"}
    assert consent == {"s1": True, "s2": False}


def test_transcripts_take_the_first_sentence_of_each_call() -> None:
    export = {
        "calls": [
            {
                "call": {"session_id": "s1"},
                "conversations": [
                    {
                        "messages": [
                            {"role": "assistant", "text": "Hinweis"},
                            {"role": "user", "text": "Erste Frage"},
                            {"role": "user", "text": "Zweite Frage"},
                        ]
                    }
                ],
            }
        ]
    }
    assert transcripts(export) == {"s1": "Erste Frage"}


def test_evaluate_against_the_limits() -> None:
    calls = [
        Call(
            session=f"s{i}",
            started=f"2026-12-17T10:{i:02d}:00+00:00",
            turns=[
                {
                    "answer": True,
                    "speech_end": 0,
                    "transcript": 300,
                    "api_sent": 310,
                    "api_reply": 1210,
                    "first_audible": 1600,
                }
            ],
            ended=True,
        )
        for i in range(20)
    ]
    calls[0].barge_ins.append({"bot_started": 1600, "speech_start": 4000, "flushed": 4200})
    sheet = [{"script": "P01", "consent": "ja", "handover": i == 0} for i in range(20)]
    outcomes = {f"s{i}": "transferred" if i == 0 else "caller_hung_up" for i in range(20)}
    consent = {f"s{i}": True for i in range(20)}
    spoken = {f"s{i}": "eins zwei drei" for i in range(20)}
    found = evaluate(
        calls,
        outcomes=outcomes,
        consent=consent,
        spoken=spoken,
        scripts={"P01": "eins zwei drei"},
        sheet=sheet,
    )
    results = {r.name: r for r in found}
    assert results["Antwortzeit Median (20 Antworten)"].value == "1.600 ms"
    assert results["Anteil voicegw Median"].value == "690 ms"
    assert all(r.passed is not False for r in results.values()), results


def test_main_writes_a_table(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "v.log").write_text("", encoding="utf-8")
    (tmp_path / "a.log").write_text("", encoding="utf-8")
    (tmp_path / "e.json").write_text('{"calls": []}', encoding="utf-8")
    code = main(
        [
            "--voicegw-log", str(tmp_path / "v.log"),
            "--api-log", str(tmp_path / "a.log"),
            "--export", str(tmp_path / "e.json"),
            "--scripts", str(ROOT / "data/benchmark/telefon.json"),
            "--sheet", str(ROOT / "voicegw/measurement/call_sheet.json"),
        ]
    )  # fmt: skip
    assert code == 0
    assert "| Kriterium | Wert | Grenze | Ergebnis |" in capsys.readouterr().out
