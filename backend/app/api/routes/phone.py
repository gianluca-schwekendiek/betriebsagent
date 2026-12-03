"""Webhook of sipgate Flow (decision 0038): text events in, actions out.

No session and no CSRF token: sipgate is no browser. The shared secret in X-API-TOKEN is checked
in constant time and read for every request, so a new or deleted token works without a restart.
Without a token the endpoint is off and looks like any unknown path.
"""

import json
import logging
from typing import Final

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from app.api.security import StateDep
from app.channels.interface import InvalidPhoneEventError, token_matches, webhook_token

router = APIRouter(tags=["phone"])
log = logging.getLogger("app.api.phone")

TOKEN_HEADER: Final = "X-API-TOKEN"  # noqa: S105
# sipgate's events are small; Caddy has the same limit.
MAX_BODY_BYTES: Final = 64 * 1024


@router.post("/sipgate", include_in_schema=False)
async def sipgate(request: Request, state: StateDep) -> Response:
    token = webhook_token(state.settings) if state.phone is not None else None
    if state.phone is None or token is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    if not token_matches(token, request.headers.get(TOKEN_HEADER)):
        if TOKEN_HEADER not in request.headers and "X-API-Key" in request.headers:
            # One page of the sipgate documentation names this header; the value is not logged.
            log.warning("phone webhook sent X-API-Key instead of X-API-TOKEN")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unauthorized")
    length = request.headers.get("content-length", "0")
    if not length.isdigit() or int(length) > MAX_BODY_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Too large")
    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Too large")
    try:
        actions = await state.phone.handle(json.loads(body))
    except ValueError, InvalidPhoneEventError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bad Request") from None
    if not actions:
        # Nothing to do; sipgate also expects this after the end of a call.
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    return JSONResponse(actions)
