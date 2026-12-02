"""Links between Slack accounts and app accounts.

A person creates a code in the web UI, where the second factor applies, and sends it to the app
in Slack. The code is valid once and only for a short time; only its hash is stored.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

from sqlalchemy import delete, func, or_, select

from app.channels.models import SlackLink, SlackLinkCode
from app.core.db import Database

# Without characters that are easily confused (0/O, 1/I/L).
_ALPHABET: Final = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE_LENGTH: Final = 8
CODE_MINUTES: Final = 10


@dataclass(frozen=True, slots=True, kw_only=True)
class SlackLinkInfo:
    team_id: str
    slack_user_id: str
    created_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkCode:
    """The code as shown to the person, for example ABCD-EFGH."""

    code: str
    expires_at: datetime


def _normalized(code: str) -> str:
    return "".join(char for char in code.upper() if char in _ALPHABET)


def _hash(code: str) -> str:
    return hashlib.sha256(_normalized(code).encode("ascii")).hexdigest()


class SlackLinks:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def new_code(self, user_id: uuid.UUID) -> LinkCode:
        """A new code for this person; earlier codes of the person become invalid."""
        raw = "".join(secrets.choice(_ALPHABET) for _ in range(_CODE_LENGTH))
        async with self._db.transaction() as s:
            await s.execute(delete(SlackLinkCode).where(SlackLinkCode.user_id == user_id))
            expires_at: datetime = (
                await s.execute(select(func.clock_timestamp() + timedelta(minutes=CODE_MINUTES)))
            ).scalar_one()
            s.add(SlackLinkCode(code_hash=_hash(raw), user_id=user_id, expires_at=expires_at))
        return LinkCode(code=f"{raw[:4]}-{raw[4:]}", expires_at=expires_at)

    async def redeem(self, code: str, team_id: str, slack_user_id: str) -> uuid.UUID | None:
        """Link the Slack account with the person of a valid code. None: no valid code.

        The code is deleted in any case of a match; an earlier link of either side is replaced.
        """
        if len(_normalized(code)) != _CODE_LENGTH:
            return None
        async with self._db.transaction() as s:
            row = await s.get(SlackLinkCode, _hash(code), with_for_update=True)
            if row is None:
                return None
            user_id = row.user_id
            valid = row.expires_at > (await s.execute(select(func.clock_timestamp()))).scalar_one()
            await s.delete(row)
            if not valid:
                return None
            await s.execute(
                delete(SlackLink).where(
                    or_(
                        SlackLink.user_id == user_id,
                        (SlackLink.team_id == team_id) & (SlackLink.slack_user_id == slack_user_id),
                    )
                )
            )
            s.add(SlackLink(user_id=user_id, team_id=team_id, slack_user_id=slack_user_id))
            return user_id

    async def user_for(self, team_id: str, slack_user_id: str) -> uuid.UUID | None:
        async with self._db.transaction() as s:
            found: uuid.UUID | None = await s.scalar(
                select(SlackLink.user_id).where(
                    SlackLink.team_id == team_id, SlackLink.slack_user_id == slack_user_id
                )
            )
            return found

    async def link_of(self, user_id: uuid.UUID) -> SlackLinkInfo | None:
        async with self._db.transaction() as s:
            row = await s.get(SlackLink, user_id)
            if row is None:
                return None
            return SlackLinkInfo(
                team_id=row.team_id, slack_user_id=row.slack_user_id, created_at=row.created_at
            )

    async def unlink(self, user_id: uuid.UUID) -> bool:
        """Remove the link and open codes of a person."""
        async with self._db.transaction() as s:
            await s.execute(delete(SlackLinkCode).where(SlackLinkCode.user_id == user_id))
            result = await s.execute(
                delete(SlackLink).where(SlackLink.user_id == user_id).returning(SlackLink.user_id)
            )
            return bool(result.all())
