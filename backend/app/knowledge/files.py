"""Source "files": documents in a folder, shared only through the access file `zugriff.json`.

A file without an entry is never indexed (deny by default). The version of a document covers its
bytes and its access entry, so a changed right is picked up like a changed text.
"""

import asyncio
import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

from app.knowledge.extract import SUPPORTED, extract_text
from app.knowledge.types import AccessTags, Changes, KnowledgeError, SourceDocument

ACCESS_FILE: Final = "zugriff.json"
_NAME_MAX: Final = 512


def _strings(value: Any, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise KnowledgeError(f"access file: {field} must be a list of names")
    return tuple(sorted(set(value)))


def _access(entry: Any) -> AccessTags:
    if not isinstance(entry, dict) or set(entry) - {"public", "roles", "areas"}:
        raise KnowledgeError("access file: unknown or missing fields")
    public = entry.get("public", False)
    if not isinstance(public, bool):
        raise KnowledgeError("access file: public must be true or false")
    roles = _strings(entry.get("roles", []), "roles")
    areas = _strings(entry.get("areas", []), "areas")
    if not public and not (roles and areas):
        raise KnowledgeError("access file: a document needs public or both roles and areas")
    return AccessTags(public=public, roles=roles, areas=areas)


class FileSource:
    """Reads the folder on every call; there is no cursor because files have no history."""

    def __init__(self, root: Path, max_bytes: int, name: str = "files") -> None:
        self._root = root
        self._max_bytes = max_bytes
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    def _path(self, external_id: str) -> Path | None:
        """The file for an entry, only inside the folder and only a supported type."""
        if len(external_id) > _NAME_MAX or external_id.startswith(("/", "\\")):
            return None
        root = self._root.resolve()
        path = (root / external_id).resolve()
        if not path.is_relative_to(root) or path.suffix.lower() not in SUPPORTED:
            return None
        return path if path.is_file() else None

    def _entries(self) -> dict[str, AccessTags]:
        try:
            raw = json.loads((self._root / ACCESS_FILE).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            raise KnowledgeError("access file cannot be read") from exc
        documents = raw.get("documents") if isinstance(raw, dict) else None
        if not isinstance(documents, dict):
            raise KnowledgeError("access file: documents missing")
        return {name: _access(entry) for name, entry in documents.items()}

    def _version(self, data: bytes, access: AccessTags) -> str:
        digest = hashlib.sha256(data)
        digest.update(repr((access.public, access.roles, access.areas)).encode())
        return digest.hexdigest()

    def _current(self) -> dict[str, str]:
        """Every shared, existing file with its version."""
        current: dict[str, str] = {}
        for name, access in self._entries().items():
            path = self._path(name)
            if path is not None and path.stat().st_size <= self._max_bytes:
                current[name] = self._version(path.read_bytes(), access)
        return current

    async def changes_since(self, cursor: str | None, known: Mapping[str, str]) -> Changes:
        current = await asyncio.to_thread(self._current)
        changed = tuple(
            sorted(name for name, version in current.items() if known.get(name) != version)
        )
        return Changes(external_ids=changed, cursor=cursor)

    async def deletions_since(self, cursor: str | None, known: Mapping[str, str]) -> list[str]:
        del cursor  # files have no history: compare the folder with the index
        current = await asyncio.to_thread(self._current)
        return sorted(set(known) - set(current))

    def _read(self, external_id: str) -> SourceDocument | None:
        access = self._entries().get(external_id)
        path = self._path(external_id)
        if access is None or path is None or path.stat().st_size > self._max_bytes:
            return None
        # Text and version come from the same bytes, even if the file changes meanwhile.
        data = path.read_bytes()
        return SourceDocument(
            external_id=external_id,
            title=path.stem.replace("-", " ").replace("_", " "),
            version=self._version(data, access),
            access=access,
            text=extract_text(path.suffix.lower(), data),
        )

    async def fetch(self, external_id: str) -> SourceDocument | None:
        return await asyncio.to_thread(self._read, external_id)
