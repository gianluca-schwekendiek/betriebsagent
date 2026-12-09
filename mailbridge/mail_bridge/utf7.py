"""Folder names in IMAP's modified UTF-7 (RFC 3501, 5.1.3), such as `Entw&APw-rfe`."""

import base64


def encode(name: str) -> str:
    out: list[str] = []
    pending: list[str] = []

    def flush() -> None:
        if pending:
            data = base64.b64encode("".join(pending).encode("utf-16-be")).decode()
            out.append("&" + data.rstrip("=").replace("/", ",") + "-")
            pending.clear()

    for char in name:
        if 0x20 <= ord(char) <= 0x7E:  # noqa: PLR2004 (printable ASCII)
            flush()
            out.append("&-" if char == "&" else char)
        else:
            pending.append(char)
    flush()
    return "".join(out)


def decode(name: str) -> str:
    """Raises ValueError for a name that is not modified UTF-7."""
    out: list[str] = []
    position = 0
    while position < len(name):
        char = name[position]
        if char != "&":
            out.append(char)
            position += 1
            continue
        end = name.index("-", position)
        chunk = name[position + 1 : end]
        if chunk:
            data = chunk.replace(",", "/")
            data += "=" * (-len(data) % 4)
            out.append(base64.b64decode(data, validate=True).decode("utf-16-be"))
        else:
            out.append("&")
        position = end + 1
    return "".join(out)
