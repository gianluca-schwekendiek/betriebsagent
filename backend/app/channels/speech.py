"""What the agent says on the phone (decision 0038): spoken text and replies to callers.

Model text is read aloud, so it is cleaned first: no source labels, no Markdown, no invisible
characters, and not too long. The transcript stores exactly what is spoken. Texts are German and
address the caller with "Sie".
"""

import re
import unicodedata
from typing import Final

from app.approvals.interface import ApprovalInfo
from app.channels.render import Reply
from app.workflows.interface import CaseInfo

# A spoken answer is cut after this many characters, at the end of a sentence where possible.
SPEECH_MAX: Final = 600
# A label, also with "Quelle:" in front or several in a row: the code names the titles itself.
_SOURCE_LABEL: Final = re.compile(
    r"\s*\(?\s*(?:Quellen?:\s*)?\[Q\d+\](?:\s*(?:,|und)\s*\[Q\d+\])*(?:\s*\))?", re.IGNORECASE
)
_CODE_FENCE: Final = re.compile(r"```[^\n]*\n?")
_LINK: Final = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_URL: Final = re.compile(r"https?://\S+")
_LINE_MARK: Final = re.compile(r"^\s*(?:#{1,6}\s+|>\s*|[-*+]\s+|\d+[.)]\s+|\|)", re.MULTILINE)
_EMPHASIS: Final = re.compile(r"(\*\*|__|\*|_|~~|`)(?=\S)(.+?)(?<=\S)\1")
_TABLE_RULE: Final = re.compile(r"^\s*\|?\s*:?-{3,}.*$", re.MULTILINE)
_LEFTOVER: Final = re.compile(r"[*_`#|>~]+")
_SPACE: Final = re.compile(r"\s+")
_SENTENCE_END: Final = re.compile(r"[.!?](?=\s|$)")

ANSWERED: Final = "Ich habe Ihr Anliegen aufgenommen. Ein Mitarbeiter prüft es."
# Not spoken: the call says whether it puts the caller through. A note in the transcript.
HANDED_OVER: Final = "An einen Mitarbeiter übergeben."
_UNCLEAR: Final = "Ob Ihr Anliegen gespeichert wurde, ist unklar. Ein Mitarbeiter prüft das."
_NOT_CREATED: Final = "Ihr Anliegen wurde nicht als Ticket angelegt. Ein Mitarbeiter übernimmt es."
# Codes of a proposal decided after the call; the caller does not hear them any more.
_DECIDED_LATER: Final = frozenset({"rejected", "not_executed", "expired", "cancelled"})


def _visible(text: str) -> str:
    """Drop control and format characters (zero-width, direction marks); keep line breaks."""
    return "".join(
        char
        for char in text
        if char in "\n\t" or unicodedata.category(char) not in {"Cc", "Cf", "Co", "Cs"}
    )


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = text[:limit]
    ends = [match.end() for match in _SENTENCE_END.finditer(head)]
    if ends and ends[-1] >= limit // 2:
        return head[: ends[-1]]
    return head.rsplit(" ", 1)[0].rstrip(",;:") + " …"


def to_speech(text: str, limit: int = SPEECH_MAX) -> str:
    """Model text as one line to be read aloud."""
    text = _visible(unicodedata.normalize("NFKC", text))
    text = _SOURCE_LABEL.sub("", text)
    text = _CODE_FENCE.sub("", text)
    text = _LINK.sub(r"\1", text)
    text = _URL.sub("", text)
    text = _TABLE_RULE.sub("", text)
    text = _LINE_MARK.sub("", text)
    text = _EMPHASIS.sub(r"\2", text)
    text = _LEFTOVER.sub(" ", text)
    text = _SPACE.sub(" ", text).strip()
    return _cut(text, limit)


def _answer(info: CaseInfo) -> Reply:
    sources = [
        {"label": s.label, "title": s.title, "heading": s.heading, "source": s.source}
        for s in info.answer_sources
    ]
    titles = list(dict.fromkeys(to_speech(s.title, 120) for s in info.answer_sources))
    text = to_speech(info.answer_text or "")
    if titles:
        text = f"{text} Quelle: {', '.join(t for t in titles if t)}."
    return Reply(kind="answer", text=text, sources=sources or None)


def _executed(approval: ApprovalInfo | None) -> Reply:
    """The phone only proposes new tickets."""
    execution = approval.execution if approval is not None else None
    number = execution.external_id if execution is not None else None
    text = (
        f"Erledigt: Ihr Anliegen ist als Ticket {number} angelegt."
        if number
        else "Erledigt: Ihr Anliegen ist als Ticket angelegt."
    )
    return Reply(kind="result", text=to_speech(text), approval_id=approval.id if approval else None)


def phone_reply_for(info: CaseInfo, approval: ApprovalInfo | None) -> Reply | None:
    """The spoken reply for the current state of a caller's case; None while the agent works."""
    match info.status:
        case "new":
            return None
        case "completed":
            return _answer(info) if info.code == "answered" else _executed(approval)
        case "waiting":
            approval_id = approval.id if approval is not None else None
            return Reply(kind="proposal", text=ANSWERED, approval_id=approval_id)
        case "unclear":
            return Reply(kind="result", text=_UNCLEAR)
    # needs_human: during the call the caller is put through; a later decision only gets noted.
    text = _NOT_CREATED if info.code in _DECIDED_LATER else HANDED_OVER
    return Reply(kind="handover", text=text)
