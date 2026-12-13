"""Approvals, decisions and their single execution. Other modules use app.approvals.interface.

All deadlines use the database clock. Every state change stores its event in the same transaction.
"""

import asyncio
import hmac
import itertools
import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Final, Literal, cast

from sqlalchemy import (
    ColumnElement,
    Result,
    Select,
    and_,
    delete,
    func,
    literal_column,
    or_,
    select,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.approvals.actions import (
    ACCOUNTING_SYSTEMS,
    ACTION_RULES,
    MAIL_SYSTEMS,
    SEND_MAIL,
    TICKET_SYSTEMS,
    ActionPolicy,
    InvalidActionError,
    SystemKind,
    UnknownActionVersionError,
    fingerprint,
    validate_action,
)
from app.approvals.models import Approval, Execution
from app.approvals.types import (
    MAILBOX_REQUESTER,
    ApprovalConflictError,
    ApprovalInfo,
    ApprovalNotFoundError,
    ApprovalStatus,
    ApprovedAction,
    Decider,
    Decision,
    DecisionTimes,
    DeletionBlockedError,
    ExecutionInfo,
    ExecutionNotAllowedError,
    NewApproval,
    NotAllowedError,
    Outcome,
    Perform,
    PerformResult,
    Resolution,
    ResolutionRequest,
    UnsettledApproval,
)
from app.audit.interface import Actor, NewEvent, append_event, event_id
from app.core.db import Database
from app.core.settings import CurrentSettings, Settings

log = logging.getLogger("app.approvals")

# The systems that are set up now, for example from the connections of the page Pipelines.
UsableSystems = Callable[[], Awaitable[Collection[str]]]

_POLL_SECONDS: Final = 1.0
_MAX_SAVE_PAUSE_SECONDS: Final = 5.0
_LIST_LIMIT: Final = 200
_MAX_REASON_LENGTH: Final = 2_000
_EXTERNAL_ID: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_WRITE_KINDS: Final[tuple[SystemKind, ...]] = ("ticket", "accounting", "mail")


@dataclass(frozen=True, slots=True)
class _Claim:
    attempt_id: uuid.UUID
    action: ApprovedAction


async def _db_now(session: AsyncSession) -> datetime:
    # clock_timestamp(), not now(): the transaction may have waited for a lock.
    now: datetime = (await session.execute(select(func.clock_timestamp()))).scalar_one()
    return now


def _pairs(result: Result[Approval, Execution]) -> list[tuple[Approval, Execution | None]]:
    """Rows of an outer join: the types of SQLAlchemy do not show that there may be no execution."""
    return [(approval, execution) for approval, execution in result]


def _execution_info(row: Execution) -> ExecutionInfo:
    return ExecutionInfo(
        started_at=row.started_at,
        deadline_at=row.deadline_at,
        outcome=cast("Outcome | None", row.outcome),
        outcome_code=row.outcome_code,
        external_id=row.external_id,
        finished_at=row.finished_at,
        resolution=cast("Resolution | None", row.resolution),
        resolution_reason=row.resolution_reason,
        resolved_by=row.resolved_by,
        resolved_at=row.resolved_at,
        late_outcome=cast("Outcome | None", row.late_outcome),
        late_external_id=row.late_external_id,
    )


def _approval_info(row: Approval, execution: Execution | None) -> ApprovalInfo:
    return ApprovalInfo(
        id=row.id,
        case_id=row.case_id,
        area=row.area,
        action=row.action,
        action_version=row.action_version,
        system=row.system,
        proposed_args=row.proposed_args,
        approved_args=row.approved_args,
        fingerprint=row.fingerprint,
        reason=row.reason,
        status=cast("ApprovalStatus", row.status),
        requested_by=row.requested_by,
        created_at=row.created_at,
        expires_at=row.expires_at,
        decided_by=row.decided_by,
        decided_at=row.decided_at,
        execute_until=row.execute_until,
        execution=_execution_info(execution) if execution is not None else None,
    )


def _validated(row: Approval, args: dict[str, Any], policy: ActionPolicy) -> dict[str, Any]:
    action = validate_action(
        row.action, row.action_version, row.system, row.area, args, policy=policy, existing=True
    )
    return action.model_dump(mode="json")


def _fingerprint(row: Approval, args: dict[str, Any]) -> str:
    return fingerprint(row.action, row.action_version, row.system, row.area, args)


def approval_id_for(case_id: uuid.UUID, run_no: int) -> uuid.UUID:
    """The fixed ID of the approval of one agent run, also after its deletion."""
    return uuid.uuid5(case_id, f"approval:{run_no}")


def may_decide(action: str, decider: Decider) -> bool:
    rule = ACTION_RULES.get(action)
    return rule is not None and rule.area in decider.areas and bool(rule.roles & decider.roles)


def _check_may_decide(row: Approval, decider: Decider) -> None:
    if not may_decide(row.action, decider):
        raise NotAllowedError


async def _record(
    session: AsyncSession,
    row: Approval,
    key: str,
    kind: str,
    code: str,
    *,
    user_id: uuid.UUID | None = None,
    actor: Actor = "system",
) -> None:
    event = NewEvent(
        id=event_id(row.case_id, f"approval:{row.id}:{key}"),
        case_id=row.case_id,
        area=row.area,
        kind=kind,
        actor="user" if user_id is not None else actor,
        actor_user_id=user_id,
        approval_id=row.id,
        code=code,
    )
    await append_event(session, event)


def _may_see(decider: Decider) -> ColumnElement[bool]:
    """Approvals of the own areas. A mail a person had written was drafted with that person's
    rights (decision 0060): besides them, only those who decide about mails see it."""
    in_area = Approval.area.in_(decider.areas)
    if decider.roles & ACTION_RULES[SEND_MAIL].roles:
        return in_area
    own = Approval.requested_by.in_((decider.user_id, MAILBOX_REQUESTER))
    return and_(in_area, or_(Approval.action != SEND_MAIL, own))


class ApprovalService:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        current: CurrentSettings | None = None,
        *,
        usable: UsableSystems | None = None,
    ) -> None:
        """`current` gives the values an admin changed (decision 0046); without it, the start
        values apply. `usable` names the systems that are set up now; with it, an approval keeps
        its own ticket system after the configured one changed (decisions 0030, 0053). Without
        it, only the configured ticket system counts, as before."""
        if settings.execution_claim_seconds <= settings.execution_timeout_seconds:
            msg = "execution_claim_seconds must be longer than execution_timeout_seconds"
            raise ValueError(msg)
        self._db = db
        # Checks the start values, so a wrong list still stops the start of the API.
        self._start_policy = ActionPolicy.from_settings(settings)
        self._current = current
        self._usable = usable
        self._valid_for = timedelta(days=settings.approval_valid_days)
        self._executable_for = timedelta(minutes=settings.approval_execute_minutes)
        self._claim_for = timedelta(seconds=settings.execution_claim_seconds)
        self._timeout_seconds = settings.execution_timeout_seconds

    async def current_policy(self) -> ActionPolicy:
        """The ticket system and the people to assign to, as configured now."""
        if self._current is None:
            return self._start_policy
        return ActionPolicy.from_settings(await self._current())

    async def usable_ticket_systems(self) -> frozenset[str]:
        """The ticket systems that are set up now; without that knowledge, the configured one."""
        if self._usable is None:
            return frozenset({(await self.current_policy()).ticket_system})
        return frozenset(await self._usable()) & TICKET_SYSTEMS

    async def usable_systems(self) -> frozenset[str]:
        """Every system that is set up now, of all kinds (decision 0055); without that knowledge,
        the configured ones."""
        if self._usable is None:
            policy = await self.current_policy()
            return frozenset(policy.configured(kind) for kind in _WRITE_KINDS)
        return frozenset(await self._usable())

    async def _existing_policy(self) -> ActionPolicy:
        """The policy for approvals that exist: their own system while it is set up."""
        policy = await self.current_policy()
        if self._usable is None:
            return policy
        writable = TICKET_SYSTEMS | ACCOUNTING_SYSTEMS | MAIL_SYSTEMS
        return replace(policy, usable_systems=await self.usable_systems() & writable)

    # ----- proposals ------------------------------------------------------------------

    async def create(self, session: AsyncSession, new: NewApproval) -> uuid.UUID:
        """Store a proposal in the caller's transaction. Raises InvalidActionError."""
        rule = ACTION_RULES.get(new.action)
        if rule is None:
            raise InvalidActionError("action")
        policy = await self.current_policy()
        action = validate_action(
            new.action, rule.version, new.system, new.area, new.args, policy=policy
        )
        args = action.model_dump(mode="json")
        now = await _db_now(session)
        row = Approval(
            id=approval_id_for(new.case_id, new.run_no),
            case_id=new.case_id,
            run_no=new.run_no,
            area=new.area,
            action=new.action,
            action_version=rule.version,
            system=new.system,
            proposed_args=args,
            fingerprint=fingerprint(new.action, rule.version, new.system, new.area, args),
            reason=new.reason,
            requested_by=new.requested_by,
            created_at=now,
            expires_at=now + self._valid_for,
            status="pending",
        )
        session.add(row)
        await session.flush()
        await _record(session, row, "requested", "approval.requested", new.action, actor="agent")
        return row.id

    # ----- reading --------------------------------------------------------------------

    async def open_by_system(self) -> dict[str, int]:
        """Pending approvals and approved ones not yet executed, per target system, in all areas.

        After a change of the ticket system, those of the other system are blocked (0030).
        """
        async with self._db.transaction() as s:
            rows = await s.execute(
                select(Approval.system, func.count())
                .outerjoin(Execution, Execution.approval_id == Approval.id)
                .where(
                    or_(
                        Approval.status == "pending",
                        and_(Approval.status == "approved", Execution.approval_id.is_(None)),
                    )
                )
                .group_by(Approval.system)
            )
            return {str(system): int(count) for system, count in rows.all()}

    def _visible(self, decider: Decider) -> Select[Approval, Execution]:
        """The filter by rights is part of every query."""
        return (
            select(Approval, Execution)
            .outerjoin(Execution, Execution.approval_id == Approval.id)
            .where(_may_see(decider))
        )

    async def list_approvals(
        self, decider: Decider, scope: Literal["open", "all"] = "open"
    ) -> list[ApprovalInfo]:
        """`open`: waiting for a decision, being executed or waiting for a resolution."""
        query = self._visible(decider).order_by(Approval.created_at.desc()).limit(_LIST_LIMIT)
        if scope == "open":
            needs_resolution = and_(Execution.outcome == "unknown", Execution.resolution.is_(None))
            in_progress = and_(Approval.status == "approved", Execution.outcome.is_(None))
            query = query.where(or_(Approval.status == "pending", in_progress, needs_resolution))
        async with self._db.transaction() as s:
            pairs = _pairs(await s.execute(query))
            return [_approval_info(row, execution) for row, execution in pairs]

    async def decision_times(self, decider: Decider, days: int) -> DecisionTimes:
        """Decisions in the decider's areas during today (UTC) and the `days - 1` days before."""
        utc: ColumnElement[str] = literal_column("'UTC'")
        today = func.date_trunc("day", func.timezone(utc, func.now()))
        start = func.timezone(utc, today - timedelta(days=days - 1))
        minutes = func.extract("epoch", Approval.decided_at - Approval.created_at) / 60
        query = select(func.count(), func.percentile_cont(0.5).within_group(minutes)).where(
            Approval.area.in_(decider.areas),
            Approval.decided_at.is_not(None),
            Approval.decided_at >= start,
        )
        async with self._db.transaction() as s:
            decided, median = (await s.execute(query)).one()
        return DecisionTimes(
            decided=int(decided), median_minutes=None if median is None else float(median)
        )

    async def count_pending(self, decider: Decider) -> int:
        """Approvals in the decider's areas that wait for a decision (dashboard); no limit."""
        query = (
            select(func.count())
            .select_from(Approval)
            .where(_may_see(decider), Approval.status == "pending")
        )
        async with self._db.transaction() as s:
            return int(await s.scalar(query) or 0)

    async def list_for_case(self, case_id: uuid.UUID, decider: Decider) -> list[ApprovalInfo]:
        query = self._visible(decider).where(Approval.case_id == case_id).order_by(Approval.run_no)
        async with self._db.transaction() as s:
            pairs = _pairs(await s.execute(query))
            return [_approval_info(row, execution) for row, execution in pairs]

    async def get(self, approval_id: uuid.UUID, decider: Decider) -> ApprovalInfo:
        async with self._db.transaction() as s:
            query = self._visible(decider).where(Approval.id == approval_id)
            pairs = _pairs(await s.execute(query))
            if not pairs:
                raise ApprovalNotFoundError
            return _approval_info(*pairs[0])

    async def _lock(
        self, session: AsyncSession, approval_id: uuid.UUID, decider: Decider
    ) -> Approval:
        row = await session.scalar(
            select(Approval).where(Approval.id == approval_id, _may_see(decider)).with_for_update()
        )
        if row is None:
            raise ApprovalNotFoundError
        _check_may_decide(row, decider)
        return row

    # ----- decision -------------------------------------------------------------------

    async def decide(
        self, approval_id: uuid.UUID, decider: Decider, decision: Decision
    ) -> ApprovalInfo:
        """Decide once. Repeating the same decision returns the stored result.

        Raises InvalidActionError for invalid changed arguments; the approval stays pending.
        """
        policy = await self._existing_policy()
        async with self._db.transaction() as s:
            row = await self._lock(s, approval_id, decider)
            execution = await s.get(Execution, approval_id)
            if row.status != "pending":
                if self._is_repeated(row, decider, decision, policy):
                    return _approval_info(row, execution)
                raise ApprovalConflictError(row.status)
            if not hmac.compare_digest(row.fingerprint, decision.fingerprint):
                raise ApprovalConflictError("outdated")
            now = await _db_now(s)
            if row.expires_at <= now:
                raise ApprovalConflictError("expired")
            code = self._apply(row, decision, now, policy)
            row.decided_by = decider.user_id
            row.decided_at = now
            await _record(s, row, "decided", "approval.decided", code, user_id=decider.user_id)
            return _approval_info(row, execution)

    def _requested_args(
        self, row: Approval, decision: Decision, policy: ActionPolicy
    ) -> dict[str, Any]:
        if decision.kind == "change":
            args = _validated(row, dict(decision.args or {}), policy)
            rule = ACTION_RULES.get(row.action)
            if rule is not None and rule.changeable is not None:
                fixed = sorted(
                    key
                    for key in args.keys() | row.proposed_args.keys()
                    if key not in rule.changeable and args.get(key) != row.proposed_args.get(key)
                )
                if fixed:
                    raise InvalidActionError(*fixed)
            return args
        if decision.args is not None:
            raise InvalidActionError("args")
        return _validated(row, row.proposed_args, policy)

    def _apply(self, row: Approval, decision: Decision, now: datetime, policy: ActionPolicy) -> str:
        if decision.kind == "reject":
            row.status = "rejected"
            return "rejected"
        try:
            args = self._requested_args(row, decision, policy)
        except UnknownActionVersionError:
            raise ApprovalConflictError("unknown_action_version") from None
        row.status = "approved"
        row.approved_args = args
        row.approved_fingerprint = _fingerprint(row, args)
        row.execute_until = now + self._executable_for
        return "approved" if args == row.proposed_args else "approved_with_changes"

    def _is_repeated(
        self, row: Approval, decider: Decider, decision: Decision, policy: ActionPolicy
    ) -> bool:
        if row.decided_by != decider.user_id or row.fingerprint != decision.fingerprint:
            return False
        if decision.kind == "reject":
            return row.status == "rejected"
        try:
            args = self._requested_args(row, decision, policy)
        except InvalidActionError, UnknownActionVersionError:
            return False
        return row.status == "approved" and row.approved_args == args

    # ----- single execution -----------------------------------------------------------

    async def execute_once(self, approval_id: uuid.UUID, perform: Perform) -> Outcome:
        """Execute an approved action at most once, even after a crash.

        The execution row is committed before `perform` is called. If it already exists, `perform`
        is never called: the stored outcome is returned, or "unknown" after the deadline. On
        cancellation the row stays open, which also leads to "unknown".
        """
        claim = await self._claim(approval_id)
        if claim is None:
            return await self._wait_for_outcome(approval_id)
        try:
            async with asyncio.timeout(self._timeout_seconds):
                result = await perform(claim.action)
        except TimeoutError:
            result = PerformResult(outcome="unknown", code="timeout")
        except Exception as exc:  # any error may have happened after the call was sent
            # Only the type: the message could contain content.
            log.error("execution failed approval_id=%s error=%s", approval_id, type(exc).__name__)
            result = PerformResult(outcome="unknown", code="unexpected_error")
        return await self._save_result(claim, result)

    def _checked_action(
        self, row: Approval, now: datetime, policy: ActionPolicy
    ) -> ApprovedAction | str:
        """The action to perform, or the code why it must not be performed."""
        if row.approved_args is None or row.execute_until is None or row.execute_until <= now:
            return "execution_expired"
        try:
            args = validate_action(
                row.action,
                row.action_version,
                row.system,
                row.area,
                row.approved_args,
                policy=policy,
                existing=True,
            )
        except UnknownActionVersionError:
            return "unknown_action_version"
        except InvalidActionError:
            return "invalid_action"
        current = _fingerprint(row, row.approved_args)
        if not hmac.compare_digest(current, row.approved_fingerprint or ""):
            return "fingerprint_mismatch"
        account = getattr(args, "account", None)
        return ApprovedAction(
            approval_id=row.id,
            case_id=row.case_id,
            action=row.action,
            system=row.system,
            args=args,
            account_ref=None if account is None else policy.account_ref(row.system, account),
        )

    async def _claim(self, approval_id: uuid.UUID) -> _Claim | None:
        """Store the only execution. None: it already exists or must not happen."""
        policy = await self._existing_policy()
        async with self._db.transaction() as s:
            row = await s.get(Approval, approval_id, with_for_update=True)
            if row is None:
                raise ApprovalNotFoundError
            if row.status != "approved":
                raise ExecutionNotAllowedError(row.status)
            if await s.get(Execution, approval_id) is not None:
                return None
            now = await _db_now(s)
            checked = self._checked_action(row, now, policy)
            if isinstance(checked, str):
                await self._block(s, row, checked, now)
                return None
            execution = self._new_execution(row, now)
            s.add(execution)
            await _record(s, row, "started", "execution.started", row.action)
            return _Claim(attempt_id=execution.attempt_id, action=checked)

    def _new_execution(self, row: Approval, now: datetime) -> Execution:
        return Execution(
            approval_id=row.id,
            attempt_id=uuid.uuid4(),
            started_at=now,
            deadline_at=now + self._claim_for,
        )

    async def _block(self, session: AsyncSession, row: Approval, code: str, now: datetime) -> None:
        """Store the only execution as blocked, so the action can never be performed."""
        execution = self._new_execution(row, now)
        execution.outcome = "not_executed"
        execution.outcome_code = code
        execution.finished_at = now
        session.add(execution)
        await _record(session, row, "blocked", "execution.blocked", code)

    async def _wait_for_outcome(self, approval_id: uuid.UUID) -> Outcome:
        while True:
            async with self._db.transaction() as s:
                outcome = await self._outcome_or_overdue(s, approval_id)
            if outcome is not None:
                return outcome
            await asyncio.sleep(_POLL_SECONDS)

    async def _outcome_or_overdue(
        self, session: AsyncSession, approval_id: uuid.UUID
    ) -> Outcome | None:
        """The outcome; an execution without a result becomes "unknown" after its deadline."""
        execution = await session.get(Execution, approval_id, with_for_update=True)
        if execution is None:
            raise ApprovalNotFoundError
        if execution.outcome is None:
            now = await _db_now(session)
            if execution.deadline_at > now:
                return None
            execution.outcome = "unknown"
            execution.outcome_code = "no_result"
            execution.finished_at = now
            row = await session.get_one(Approval, approval_id)
            await _record(session, row, "no_result", "execution.unknown", "no_result")
        return cast("Outcome", execution.outcome)

    async def _save_result(self, claim: _Claim, result: PerformResult) -> Outcome:
        """Only saving is repeated, never the call, for as long as a claim is valid.

        A late result still replaces "unknown". Without a saved result, the row stays open and
        becomes "unknown" after its deadline.
        """
        give_up_at = time.monotonic() + self._claim_for.total_seconds()
        for attempt in itertools.count(1):
            try:
                return await self._store_result(claim, result)
            except (SQLAlchemyError, OSError) as exc:
                log.error(
                    "saving the result failed approval_id=%s attempt=%s error=%s",
                    claim.action.approval_id,
                    attempt,
                    type(exc).__name__,
                )
                if time.monotonic() >= give_up_at:
                    raise
            await asyncio.sleep(min(attempt, _MAX_SAVE_PAUSE_SECONDS))
        raise AssertionError  # unreachable

    async def _store_result(self, claim: _Claim, result: PerformResult) -> Outcome:
        approval_id = claim.action.approval_id
        key = f"{claim.attempt_id}:{result.outcome}"
        async with self._db.transaction() as s:
            row = await s.get_one(Approval, approval_id, with_for_update=True)
            execution = await s.get_one(Execution, approval_id, with_for_update=True)
            if execution.attempt_id != claim.attempt_id:
                raise ExecutionNotAllowedError
            if execution.resolution is not None:
                # A person has already decided; keep that and show the difference.
                execution.late_outcome = result.outcome
                execution.late_external_id = result.external_id
                await _record(s, row, f"late:{key}", "execution.late_result", result.outcome)
                return cast("Outcome", execution.resolution)
            already_stored = execution.outcome not in {None, "unknown"}
            if already_stored or execution.outcome == result.outcome:
                return cast("Outcome", execution.outcome)
            # First the time: a query would flush a half-changed row, which the checks reject.
            now = await _db_now(s)
            execution.outcome = result.outcome
            execution.outcome_code = result.code
            execution.external_id = result.external_id
            execution.finished_at = now
            row.settled_at = None
            await _record(s, row, f"finished:{key}", f"execution.{result.outcome}", result.code)
            return result.outcome

    # ----- resolution of unknown outcomes ---------------------------------------------

    async def resolve(
        self, approval_id: uuid.UUID, decider: Decider, request: ResolutionRequest
    ) -> ApprovalInfo:
        """Store what a person found in the external system. This never writes there."""
        external_id = self._checked_resolution(request)
        async with self._db.transaction() as s:
            row = await self._lock(s, approval_id, decider)
            execution = await s.get(Execution, approval_id, with_for_update=True)
            if execution is None or execution.outcome != "unknown":
                raise ApprovalConflictError("not_unknown")
            if execution.resolution is not None:
                same = (
                    execution.resolution,
                    execution.external_id,
                    execution.resolution_reason,
                    execution.resolved_by,
                ) == (request.resolution, external_id, request.reason, decider.user_id)
                if same:
                    return _approval_info(row, execution)
                raise ApprovalConflictError("already_resolved")
            now = await _db_now(s)
            if execution.deadline_at > now:
                # The external system may still be working on the request.
                raise ApprovalConflictError("too_early")
            execution.resolution = request.resolution
            execution.resolution_reason = request.reason
            execution.external_id = external_id
            execution.resolved_by = decider.user_id
            execution.resolved_at = now
            row.settled_at = None
            code = f"confirmed_{request.resolution}"
            await _record(s, row, "resolved", "execution.resolved", code, user_id=decider.user_id)
            return _approval_info(row, execution)

    def _checked_resolution(self, request: ResolutionRequest) -> str | None:
        if not request.reason.strip() or len(request.reason) > _MAX_REASON_LENGTH:
            raise InvalidActionError("reason")
        if "\x00" in request.reason:
            raise InvalidActionError("reason")
        has_id = request.external_id is not None
        if has_id != (request.resolution == "executed"):
            raise InvalidActionError("external_id")
        if request.external_id is not None and not _EXTERNAL_ID.fullmatch(request.external_id):
            raise InvalidActionError("external_id")
        return request.external_id

    # ----- export and deletion --------------------------------------------------------

    async def blocks_deletion(self, case_ids: Collection[uuid.UUID]) -> bool:
        """Whether an execution in these cases is running or has an unresolved outcome."""
        async with self._db.transaction() as s:
            found = await s.scalar(
                select(Execution.approval_id)
                .join(Approval, Approval.id == Execution.approval_id)
                .where(
                    Approval.case_id.in_(case_ids),
                    Execution.resolution.is_(None),
                    or_(Execution.outcome.is_(None), Execution.outcome == "unknown"),
                )
                .limit(1)
            )
            return found is not None

    async def withdraw_open(self, case_ids: Collection[uuid.UUID]) -> None:
        """Withdraw everything in these cases that is not being executed yet.

        The locks exclude a decision or claim at the same time. Started executions do not change.
        """
        async with self._db.transaction() as s:
            rows = list(
                await s.scalars(
                    select(Approval)
                    .where(
                        Approval.case_id.in_(case_ids),
                        Approval.status.in_(("pending", "approved")),
                    )
                    .order_by(Approval.id)
                    .with_for_update()
                )
            )
            for row in rows:
                if await s.get(Execution, row.id) is not None:
                    continue
                if row.status == "approved":
                    await self._block(s, row, "withdrawn", await _db_now(s))
                else:
                    row.status = "cancelled"
                    await _record(s, row, "cancelled", "approval.cancelled", "withdrawn")

    async def delete_for_case(self, session: AsyncSession, case_id: uuid.UUID) -> None:
        """Delete all approvals of a case with their executions, in the caller's transaction.

        Open approvals are withdrawn first. The locks exclude a claim at the same time: it exists
        before and blocks the deletion, or it finds no approval afterwards.
        """
        rows = list(
            await session.scalars(
                select(Approval).where(Approval.case_id == case_id).with_for_update()
            )
        )
        withdrawn: list[Approval] = []
        for row in rows:
            execution = await session.get(Execution, row.id, with_for_update=True)
            if execution is None:
                if row.status in {"pending", "approved"}:
                    withdrawn.append(row)
            elif _execution_info(execution).final_outcome in {None, "unknown"}:
                raise DeletionBlockedError
        for row in withdrawn:
            await _record(session, row, "cancelled", "approval.cancelled", "case_deleted")
        await session.execute(delete(Approval).where(Approval.case_id == case_id))

    async def list_for_cases(self, case_ids: Collection[uuid.UUID]) -> list[ApprovalInfo]:
        """The approvals of these cases without an area filter, for the requester's channel."""
        if not case_ids:
            return []
        query = (
            select(Approval, Execution)
            .outerjoin(Execution, Execution.approval_id == Approval.id)
            .where(Approval.case_id.in_(case_ids))
            .order_by(Approval.created_at)
        )
        async with self._db.transaction() as s:
            pairs = _pairs(await s.execute(query))
            return [_approval_info(row, execution) for row, execution in pairs]

    async def export_for_cases(self, case_ids: Collection[uuid.UUID]) -> list[ApprovalInfo]:
        """Everything about the approvals of these cases, for the export per person."""
        query = (
            select(Approval, Execution)
            .outerjoin(Execution, Execution.approval_id == Approval.id)
            .where(Approval.case_id.in_(case_ids))
            .order_by(Approval.created_at)
        )
        async with self._db.transaction() as s:
            pairs = _pairs(await s.execute(query))
            return [_approval_info(row, execution) for row, execution in pairs]

    async def export_decisions(self, user_id: uuid.UUID) -> list[dict[str, object]]:
        """What a user decided or resolved in cases of others, without the content of others."""
        query = (
            select(Approval, Execution)
            .outerjoin(Execution, Execution.approval_id == Approval.id)
            .where(
                Approval.requested_by != user_id,
                or_(Approval.decided_by == user_id, Execution.resolved_by == user_id),
            )
            .order_by(Approval.created_at)
        )
        result: list[dict[str, object]] = []
        async with self._db.transaction() as s:
            for row, execution in _pairs(await s.execute(query)):
                entry: dict[str, object] = {"approval_id": row.id, "case_id": row.case_id}
                if row.decided_by == user_id:
                    entry |= {"status": row.status, "decided_at": row.decided_at}
                if execution is not None and execution.resolved_by == user_id:
                    entry |= {
                        "resolution": execution.resolution,
                        "resolution_reason": execution.resolution_reason,
                        "resolved_at": execution.resolved_at,
                    }
                result.append(entry)
        return result

    # ----- follow-up work (dispatcher) ------------------------------------------------

    async def settle_after_restore(self) -> tuple[int, int]:
        """After a restore (decisions 0021, 0043): what happened after the backup is unknown.

        A pending approval may have been approved and executed after the backup; a second
        approval would write twice, so it is cancelled. An approved action without an execution
        may have been performed after the backup too: it gets an execution with an unknown
        outcome, which a person clarifies in the target system. Executions without a result
        become unknown at their deadline anyway. Returns (cancelled, unknown).
        """
        async with self._db.transaction() as s:
            now = await _db_now(s)
            rows = list(
                await s.scalars(
                    select(Approval)
                    .where(Approval.status.in_(("pending", "approved")))
                    .order_by(Approval.id)
                    .with_for_update()
                )
            )
            cancelled = unknown = 0
            for row in rows:
                if row.status == "pending":
                    row.status = "cancelled"
                    await _record(s, row, "restored", "approval.cancelled", "restored")
                    cancelled += 1
                elif await s.get(Execution, row.id) is None:
                    execution = self._new_execution(row, now)
                    # Nothing runs any more: a person may clarify it right away.
                    execution.deadline_at = now
                    execution.outcome = "unknown"
                    execution.outcome_code = "restored"
                    execution.finished_at = now
                    s.add(execution)
                    await _record(s, row, "restored", "execution.unknown", "restored")
                    unknown += 1
        return cancelled, unknown

    async def expire_due(self) -> int:
        """Expire approvals whose decision period has passed."""
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(Approval)
                .where(Approval.status == "pending", Approval.expires_at <= func.clock_timestamp())
                .with_for_update(skip_locked=True)
                .limit(_LIST_LIMIT)
            )
            expired = list(rows)
            for row in expired:
                row.status = "expired"
                await _record(s, row, "expired", "approval.expired", "expired")
            return len(expired)

    async def close_overdue_executions(self) -> int:
        """Executions without a result after their deadline have an unknown outcome."""
        async with self._db.transaction() as s:
            overdue = list(
                await s.scalars(
                    select(Execution.approval_id)
                    .where(
                        Execution.outcome.is_(None),
                        Execution.deadline_at <= func.clock_timestamp(),
                    )
                    .limit(_LIST_LIMIT)
                )
            )
        for approval_id in overdue:
            async with self._db.transaction() as s:
                await self._outcome_or_overdue(s, approval_id)
        return len(overdue)

    async def close_expired_approvals(self) -> int:
        """Approved actions that were not started in time are blocked for good.

        This also ends the waiting if the workflow that should execute them is stuck.
        """
        async with self._db.transaction() as s:
            expired = list(
                await s.scalars(
                    select(Approval.id)
                    .outerjoin(Execution, Execution.approval_id == Approval.id)
                    .where(
                        Approval.status == "approved",
                        Approval.execute_until <= func.clock_timestamp(),
                        Execution.approval_id.is_(None),
                    )
                    .limit(_LIST_LIMIT)
                )
            )
        for approval_id in expired:
            # The period has passed, so this can only store the blocked execution.
            if await self._claim(approval_id) is not None:
                raise AssertionError
        return len(expired)

    async def system_to_execute(self, approval_id: uuid.UUID) -> str | None:
        """The system of an action that may still be executed, otherwise None."""
        async with self._db.transaction() as s:
            system: str | None = await s.scalar(
                select(Approval.system)
                .outerjoin(Execution, Execution.approval_id == Approval.id)
                .where(
                    Approval.id == approval_id,
                    Approval.status == "approved",
                    Approval.execute_until > func.clock_timestamp(),
                    Execution.approval_id.is_(None),
                )
            )
            return system

    async def list_unsettled(self) -> list[UnsettledApproval]:
        async with self._db.transaction() as s:
            rows = await s.execute(
                select(Approval, Execution)
                .outerjoin(Execution, Execution.approval_id == Approval.id)
                .where(Approval.status != "pending", Approval.settled_at.is_(None))
                .order_by(Approval.created_at)
                .limit(_LIST_LIMIT)
            )
            return [
                UnsettledApproval(
                    id=row.id,
                    case_id=row.case_id,
                    status=cast("ApprovalStatus", row.status),
                    has_execution=execution is not None,
                    final_outcome=(
                        _execution_info(execution).final_outcome if execution is not None else None
                    ),
                )
                for row, execution in _pairs(rows)
            ]

    async def settle(self, session: AsyncSession, seen: UnsettledApproval) -> bool:
        """Mark as reflected in the case, in the transaction that updates the case.

        False if the state has changed since `seen` was read; the caller must not use it then.
        """
        row = await session.get(Approval, seen.id, with_for_update=True)
        if row is None or row.status != seen.status or row.settled_at is not None:
            return False
        execution = await session.get(Execution, seen.id)
        outcome = _execution_info(execution).final_outcome if execution is not None else None
        if outcome != seen.final_outcome:
            return False
        row.settled_at = await _db_now(session)
        return True
