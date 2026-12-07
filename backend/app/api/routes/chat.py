"""Web chat: conversations of the signed-in person. Nobody else sees their content."""

import uuid

from fastapi import APIRouter, status

from app.agent.interface import check_selectable, model_label, model_name, selectable_models
from app.api.schemas import (
    ConversationResponse,
    ConversationSummaryResponse,
    LinkCodeResponse,
    MessageCreateRequest,
    MessageResponse,
    MessageSourceResponse,
    ModelChoiceResponse,
    ModelsResponse,
    SlackLinkResponse,
)
from app.api.security import CurrentUser, StateDep, WritingUser, to_decider
from app.approvals.interface import CREATE_TICKET, NotAllowedError, may_decide
from app.channels.interface import ConversationInfo, ConversationSummary
from app.channels.interface import MessageInfo as ChannelMessage

router = APIRouter(tags=["chat"])


def _choice(model_id: str) -> ModelChoiceResponse:
    return ModelChoiceResponse(id=model_id, label=model_label(model_id))


def _summary(info: ConversationSummary) -> ConversationSummaryResponse:
    return ConversationSummaryResponse(
        id=info.id,
        channel=info.channel,
        title=info.title,
        created_at=info.created_at,
        updated_at=info.updated_at,
        busy=info.busy,
        waiting_approval=info.waiting_approval,
    )


def _message(info: ChannelMessage) -> MessageResponse:
    return MessageResponse(
        id=info.id,
        role=info.role,
        kind=info.kind,
        text=info.text,
        sources=[
            MessageSourceResponse(
                label=source.label,
                title=source.title,
                heading=source.heading,
                source=source.source,
                external_id=source.external_id,
            )
            for source in info.sources
        ],
        case_id=info.case_id,
        approval_id=info.approval_id,
        created_at=info.created_at,
        model=info.model,
    )


def _conversation(info: ConversationInfo) -> ConversationResponse:
    return ConversationResponse(
        **_summary(info).model_dump(),
        messages=[_message(message) for message in info.messages],
        model=info.model,
    )


def _check_may_chat(user: CurrentUser) -> None:
    """The same people as for test requests (decision 0026): they may decide about proposals."""
    if not may_decide(CREATE_TICKET, to_decider(user)):
        raise NotAllowedError


@router.get("/models")
async def list_models(state: StateDep, user: CurrentUser) -> ModelsResponse:
    """The models a person may choose for a chat or a test request (decision 0054)."""
    _check_may_chat(user)
    settings = state.settings
    return ModelsResponse(
        choices=[_choice(model) for model in selectable_models(settings)],
        defaults={
            "triage": _choice(model_name(settings, "triage")),
            "support": _choice(model_name(settings, "support")),
        },
    )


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
        owner_id=user.id,
        request_id=body.request_id,
        text=body.text,
        model=check_selectable(state.settings, body.model),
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
        model=check_selectable(state.settings, body.model),
    )
    return _conversation(info)


# ----- Slack link ---------------------------------------------------------------------


async def _link(state: StateDep, user_id: uuid.UUID) -> SlackLinkResponse:
    info = await state.slack_links.link_of(user_id)
    return SlackLinkResponse(
        enabled=state.slack_enabled,
        linked=info is not None,
        linked_at=info.created_at if info is not None else None,
    )


@router.get("/slack/link")
async def slack_link(state: StateDep, user: CurrentUser) -> SlackLinkResponse:
    return await _link(state, user.id)


@router.post("/slack/link-code", status_code=status.HTTP_201_CREATED)
async def slack_link_code(state: StateDep, user: WritingUser) -> LinkCodeResponse:
    """A one-time code: sent to the app in Slack, it links the Slack account to this person."""
    _check_may_chat(user)
    code = await state.slack_links.new_code(user.id)
    return LinkCodeResponse(code=code.code, expires_at=code.expires_at)


@router.post("/slack/unlink")
async def slack_unlink(state: StateDep, user: WritingUser) -> SlackLinkResponse:
    await state.slack_links.unlink(user.id)
    return await _link(state, user.id)
