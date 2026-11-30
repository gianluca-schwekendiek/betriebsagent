"""Shared dependencies: token check, session factory, 404 helper."""

import secrets
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


def require_token(request: Request, x_mock_token: Annotated[str | None, Header()] = None) -> None:
    expected: str = request.app.state.token
    if x_mock_token is None or not secrets.compare_digest(x_mock_token.encode(), expected.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="invalid token")


def get_sessions(request: Request) -> async_sessionmaker[AsyncSession]:
    sessions: async_sessionmaker[AsyncSession] = request.app.state.sessions
    return sessions


# Handlers open the transaction themselves, so it is committed before the response is sent.
SessionsDep = Annotated[async_sessionmaker[AsyncSession], Depends(get_sessions)]


def found[T](value: T | None, what: str) -> T:
    if value is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"{what} not found")
    return value
