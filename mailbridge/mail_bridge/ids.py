"""IDs of mails: `<arrival in ms>-<folder>-<UIDVALIDITY>-<UID>` (decision 0061).

The arrival (INTERNALDATE) comes first, so IDs sort by time and the next page needs only the
ID of the last mail, not the mail itself: a deleted or moved mail never stops the reading. The
folder is `i` for INBOX and `r` for the folder of invoices. An ID fits the pipelines' rule for
IDs in URLs, `^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$`.
"""

import re
from dataclasses import dataclass
from typing import Final, Literal

Folder = Literal["i", "r"]
_ID: Final = re.compile(r"^([0-9]{1,15})-([ir])-([0-9]{1,10})-([0-9]{1,10})$")
# What the connection test asks for: no server gives UIDVALIDITY 0, so the answer is "not found"
# after the sign-in at IMAP and SMTP (pipelines/imap/README.md).
TEST_ID: Final = "0-i-0-0"


@dataclass(frozen=True, slots=True, order=True)
class MailId:
    ms: int
    folder: Folder
    uidvalidity: int
    uid: int

    def __str__(self) -> str:
        return f"{self.ms}-{self.folder}-{self.uidvalidity}-{self.uid}"


def parse_id(text: str) -> MailId | None:
    match = _ID.fullmatch(text)
    if match is None:
        return None
    folder: Folder = "i" if match[2] == "i" else "r"
    return MailId(int(match[1]), folder, int(match[3]), int(match[4]))
