"""Web chat: conversations of the signed-in person. Nobody else sees their content."""

import uuid

from fastapi import APIRouter, status

from app.api.schemas import (
    ConversationResponse,
    ConversationSummaryResponse,
    MessageCreateRequest,
    MessageResponse,
    MessageSourceResponse,
)
from app.api.security import CurrentUser, StateDep, WritingUser, to_decider
from app.approvals.interface import CREATE_TICKET, NotAllowedError, may_decide
from app.channels.interface import ConversationInfo, ConversationSummary
from app.channels.interface import MessageInfo as ChannelMessage

router = APIRouter(tags=["chat"])


def _summary(info: ConversationSummary) -> ConversationSummaryResponse:
    return ConversationSummaryResponse(
        id=info.id,
        channel=info.channel,
        title=info.title,
        created_at=info.created_at,
        updated_at=info.updated_at,
    )


def _message(info: ChannelMessage) -> MessageResponse:
    return MessageResponse(
        id=info.id,
        role=info.role,
        kind=info.kind,
        text=info.text,
        sources=[
            MessageSourceResponse(
                label=source.label, title=source.title, heading=source.heading, source=source.source
            )
            for source in info.sources
        ],
        case_id=info.case_id,
        approval_id=info.approval_id,
        created_at=info.created_at,
    )


def _conversation(info: ConversationInfo) -> ConversationResponse:
    return ConversationResponse(
        **_summary(info).model_dump(),
        busy=info.busy,
        messages=[_message(message) for message in info.messages],
    )


def _check_may_chat(user: CurrentUser) -> None:
    """The same people as for test requests (decision 0026): they may decide about proposals."""
    if not may_decide(CREATE_TICKET, to_decider(user)):
        raise NotAllowedError


@router.get("/conversations")
async def list_conversations(
    state: StateDep, user: CurrentUser
) -> list[ConversationSummaryResponse]:
    return [_summary(info) for info in await state.conversations.list_for(user.id)]


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
async def start_conversation(
    body: MessageCreateRequest, state: StateDep, user: WritingUser
) -> ConversationResponse:
    """A new conversation with its first message. Sending it again changes nothing."""
    _check_may_chat(user)
    info = await state.conversations.start(
        owner_id=user.id, request_id=body.request_id, text=body.text
    )
    return _conversation(info)


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: uuid.UUID, state: StateDep, user: CurrentUser
) -> ConversationResponse:
    return _conversation(await state.conversations.get(user.id, conversation_id))


@router.post("/conversations/{conversation_id}/messages", status_code=status.HTTP_201_CREATED)
async def post_message(
    conversation_id: uuid.UUID, body: MessageCreateRequest, state: StateDep, user: WritingUser
) -> ConversationResponse:
    """The next message. While the agent works on the last one, the answer is 409."""
    _check_may_chat(user)
    info = await state.conversations.post(
        owner_id=user.id,
        conversation_id=conversation_id,
        request_id=body.request_id,
        text=body.text,
    )
    return _conversation(info)
