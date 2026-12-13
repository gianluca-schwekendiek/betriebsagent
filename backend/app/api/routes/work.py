"""Cases, approvals and their history. Every query is limited to the areas of the user."""

import uuid
from collections.abc import Iterable
from dataclasses import replace
from typing import Literal

from fastapi import APIRouter, status

from app.agent.interface import check_selectable
from app.api.schemas import (
    ApprovalResponse,
    AssigneeResponse,
    CaseCreateRequest,
    CaseDetailResponse,
    CaseResponse,
    DecisionRequest,
    EventResponse,
    ExecutionResponse,
    ResolutionCreateRequest,
    SourceResponse,
    TicketOptionsResponse,
)
from app.api.security import CurrentUser, StateDep, WritingUser, to_decider
from app.api.state import AppState
from app.approvals.interface import (
    CREATE_TICKET,
    ApprovalInfo,
    Decider,
    Decision,
    NotAllowedError,
    ResolutionRequest,
    may_decide,
)
from app.auth.interface import AREA_SUPPORT, ROLE_EMPLOYEE, ROLE_MANAGEMENT, UserInfo
from app.channels.interface import ConversationRecords
from app.workflows.interface import MAILBOX_USER, CaseInfo

router = APIRouter(tags=["work"])

DELETED_USER = "gelöschter Nutzer"
MAILBOX = "Postfach des Agenten"
CALLER = "Anrufer (Telefon)"
_TITLE_LENGTH = 120
_HIDDEN = "Chat-Nachricht, nur für die fragende Person sichtbar"
_HIDDEN_CALL = "Anruf, nur für Mitarbeiter und Leitung im Support sichtbar"
# These cases are answered with all rights of the person who asked (decisions 0031 and 0060): only
# they see request, answer and sources. Cases of the mailbox itself belong to the whole area.
_HIDDEN_BY_TASK = {
    "triage": _HIDDEN,
    "support": "Anfrage aus dem Testformular, nur für die fragende Person sichtbar",
    "mail": "Mail von der KI schreiben lassen, nur für die fragende Person sichtbar",
}
# Who reads what callers said (decision 0038); deciding follows the rules of the approval.
_CALL_READERS = frozenset({ROLE_EMPLOYEE, ROLE_MANAGEMENT})


def _for_viewer(info: CaseInfo, viewer: UserInfo) -> CaseInfo:
    """Chat, test form and requested mails are answered with the rights of the person who asked;
    only they see the content. Calls are read by employees and management of the support area.

    Others in the area see the state and the approval.
    """
    if info.task == "phone":
        if _CALL_READERS.intersection(viewer.roles):
            return info
        hidden = _HIDDEN_CALL
    elif info.task not in _HIDDEN_BY_TASK or info.requested_by in {viewer.id, MAILBOX_USER}:
        return info
    else:
        hidden = _HIDDEN_BY_TASK[info.task]
    return replace(info, request_text=hidden, answer_text=None, answer_sources=(), history=())


async def _names(state: AppState, user_ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    names: dict[uuid.UUID, str] = {}
    unknown: set[uuid.UUID] = set()
    for user_id in {user_id for user_id in user_ids if user_id is not None}:
        if user_id == MAILBOX_USER:
            names[user_id] = MAILBOX
            continue
        name = await state.auth.get_display_name(user_id)
        names[user_id] = name if name is not None else DELETED_USER
        if name is None:
            unknown.add(user_id)
    # Callers have no account: each call has its own pseudonym.
    for user_id in await ConversationRecords(state.db).callers_among(unknown):
        names[user_id] = CALLER
    return names


def _case(info: CaseInfo, names: dict[uuid.UUID, str]) -> CaseResponse:
    return CaseResponse(
        id=info.id,
        title=info.request_text.strip().splitlines()[0][:_TITLE_LENGTH],
        status=info.status,
        code=info.code,
        requested_by=names[info.requested_by],
        model=info.model,
        created_at=info.created_at,
        closed_at=info.closed_at,
        task=info.task,
    )


def _execution(info: ApprovalInfo, names: dict[uuid.UUID, str]) -> ExecutionResponse | None:
    execution = info.execution
    if execution is None:
        return None
    resolved_by = execution.resolved_by
    return ExecutionResponse(
        started_at=execution.started_at,
        deadline_at=execution.deadline_at,
        outcome=execution.outcome,
        outcome_code=execution.outcome_code,
        external_id=execution.external_id,
        finished_at=execution.finished_at,
        resolution=execution.resolution,
        resolution_reason=execution.resolution_reason,
        resolved_by=names[resolved_by] if resolved_by is not None else None,
        resolved_at=execution.resolved_at,
        late_outcome=execution.late_outcome,
        late_external_id=execution.late_external_id,
    )


def _approval_users(info: ApprovalInfo) -> list[uuid.UUID | None]:
    resolved_by = info.execution.resolved_by if info.execution is not None else None
    return [info.requested_by, info.decided_by, resolved_by]


def _approval(
    info: ApprovalInfo, decider: Decider, names: dict[uuid.UUID, str]
) -> ApprovalResponse:
    return ApprovalResponse(
        id=info.id,
        case_id=info.case_id,
        action=info.action,
        action_version=info.action_version,
        system=info.system,
        proposed_args=info.proposed_args,
        approved_args=info.approved_args,
        fingerprint=info.fingerprint,
        reason=info.reason,
        status=info.status,
        requested_by=names[info.requested_by],
        created_at=info.created_at,
        expires_at=info.expires_at,
        decided_by=names[info.decided_by] if info.decided_by is not None else None,
        decided_at=info.decided_at,
        execute_until=info.execute_until,
        execution=_execution(info, names),
        can_decide=may_decide(info.action, decider),
    )


async def _one_approval(state: AppState, info: ApprovalInfo, decider: Decider) -> ApprovalResponse:
    return _approval(info, decider, await _names(state, _approval_users(info)))


# ----- cases --------------------------------------------------------------------------


@router.post("/cases", status_code=status.HTTP_201_CREATED)
async def create_case(body: CaseCreateRequest, state: StateDep, user: WritingUser) -> CaseResponse:
    """Start a test run. Sending the same request again returns the same case."""
    if not may_decide(CREATE_TICKET, to_decider(user)):
        raise NotAllowedError
    model = check_selectable(state.settings, body.model)
    async with state.privacy.keep_account(user.id):
        info = await state.workflows.cases.create(
            user_id=user.id,
            request_id=body.request_id,
            area=AREA_SUPPORT,
            text=body.text,
            model=model,
            limited=True,
        )
    state.workflows.wake()
    return _case(info, {user.id: user.display_name})


@router.get("/cases")
async def list_cases(state: StateDep, user: CurrentUser) -> list[CaseResponse]:
    cases = await state.workflows.cases.list_cases(user.areas)
    names = await _names(state, (info.requested_by for info in cases))
    return [_case(_for_viewer(info, user), names) for info in cases]


@router.get("/cases/{case_id}")
async def get_case(case_id: uuid.UUID, state: StateDep, user: CurrentUser) -> CaseDetailResponse:
    decider = to_decider(user)
    info = _for_viewer(await state.workflows.cases.get(case_id, user.areas), user)
    approvals = await state.approvals.list_for_case(case_id, decider)
    events = await state.audit.list_events(case_id, user.areas)
    users = [info.requested_by, *(event.actor_user_id for event in events)]
    for approval in approvals:
        users.extend(_approval_users(approval))
    names = await _names(state, users)
    return CaseDetailResponse(
        **_case(info, names).model_dump(),
        request_text=info.request_text,
        answer_text=info.answer_text,
        answer_sources=[
            SourceResponse(
                label=ref.label,
                source=ref.source,
                external_id=ref.external_id,
                title=ref.title,
                heading=ref.heading,
            )
            for ref in info.answer_sources
        ],
        approvals=[_approval(approval, decider, names) for approval in approvals],
        events=[
            EventResponse(
                id=event.id,
                kind=event.kind,
                actor=event.actor,
                actor_name=names.get(event.actor_user_id) if event.actor_user_id else None,
                code=event.code,
                tool=event.tool,
                model=event.model,
                duration_ms=event.duration_ms,
                input_tokens=event.input_tokens,
                output_tokens=event.output_tokens,
                cost_usd=event.cost_usd,
                created_at=event.created_at,
            )
            for event in events
        ],
    )


# ----- approvals ----------------------------------------------------------------------


@router.get("/approvals")
async def list_approvals(
    state: StateDep, user: CurrentUser, scope: Literal["open", "all"] = "open"
) -> list[ApprovalResponse]:
    decider = to_decider(user)
    approvals = await state.approvals.list_approvals(decider, scope)
    names = await _names(state, (u for info in approvals for u in _approval_users(info)))
    return [_approval(info, decider, names) for info in approvals]


@router.get("/ticket-options")
async def ticket_options(state: StateDep, _: CurrentUser) -> TicketOptionsResponse:
    """The values the change forms may offer. The server checks every decision again."""
    policy = await state.approvals.current_policy()
    return TicketOptionsResponse(
        ticket_system=policy.ticket_system,
        assignees=[AssigneeResponse(name=n, id=i) for n, i in policy.assignees.items()],
        assignees_by_system={
            system: [AssigneeResponse(name=n, id=i) for n, i in people.items()]
            for system, people in policy.assignees_by_system.items()
        },
        mail_system=policy.mail_system,
    )


@router.get("/approvals/{approval_id}")
async def get_approval(
    approval_id: uuid.UUID, state: StateDep, user: CurrentUser
) -> ApprovalResponse:
    decider = to_decider(user)
    info = await state.approvals.get(approval_id, decider)
    return await _one_approval(state, info, decider)


@router.post("/approvals/{approval_id}/decision")
async def decide(
    approval_id: uuid.UUID, body: DecisionRequest, state: StateDep, user: WritingUser
) -> ApprovalResponse:
    decider = to_decider(user)
    decision = Decision(kind=body.kind, fingerprint=body.fingerprint, args=body.args)
    info = await state.approvals.decide(approval_id, decider, decision)
    state.workflows.wake()
    return await _one_approval(state, info, decider)


@router.post("/approvals/{approval_id}/resolution")
async def resolve(
    approval_id: uuid.UUID, body: ResolutionCreateRequest, state: StateDep, user: WritingUser
) -> ApprovalResponse:
    """Store what a person found in the external system. Nothing is written there."""
    decider = to_decider(user)
    request = ResolutionRequest(
        resolution=body.resolution, reason=body.reason, external_id=body.external_id
    )
    info = await state.approvals.resolve(approval_id, decider, request)
    state.workflows.wake()
    return await _one_approval(state, info, decider)
