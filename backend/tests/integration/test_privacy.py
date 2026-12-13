"""Retention, export and erasure: complete, blocked by unclear writes and safe to interrupt."""

import asyncio
import json
import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.approvals.interface import (
    ApprovalConflictError,
    ApprovalNotFoundError,
    Decider,
    Decision,
    ResolutionRequest,
)
from app.audit.interface import AuditService
from app.auth.service import AuthService
from app.connectors.interface import Message, WriteOutcomeUnknownError
from app.contacts.interface import ContactService
from app.core.db import Database
from app.core.settings import Settings
from app.dashboard.interface import DashboardService, Tile
from app.privacy.interface import (
    ACCOUNT_NOT_ACTIVE,
    ARTICLES,
    BLOCKED_BY_EXECUTION,
    MAILS,
    RETENTION_TYPES,
    SETTINGS_HISTORY,
    AccountNotAvailableError,
    JobInfo,
    PrivacyRuntime,
    PrivacyService,
)
from app.workflows.interface import (
    CaseConflictError,
    CaseDeletionBlockedError,
    CaseInfo,
    CaseNotFoundError,
)
from app.workflows.runtime import execute_id, intake_id, propose_id
from tests.integration.helpers import wait_until
from tests.integration.world import DECIDER, World

pytestmark = pytest.mark.anyio

MARKER = "content-marker-4711"
PASSWORD = "ein-langes-test-passwort"


class Person:
    def __init__(self, user_id: uuid.UUID, email: str) -> None:
        self.id = user_id
        self.email = email
        self.decider = Decider(
            user_id=user_id, roles=frozenset({"employee"}), areas=frozenset({"support"})
        )


class Privacy(World):
    """A world with real accounts and the privacy module."""

    def __init__(self, database: Database, settings: Settings, auth: AuthService) -> None:
        super().__init__(database, settings)
        self.auth = auth
        self.audit = AuditService(database)
        self.service = PrivacyService(database, auth, self.audit, self.approvals)

    async def person(self) -> Person:
        email = f"{uuid.uuid4().hex}@beispiel.test"
        user_id = await self.auth.create_user(
            email, "Testperson", PASSWORD, ("employee",), ("support",)
        )
        return Person(user_id, email)

    async def case_of(self, person: Person, request_id: uuid.UUID | None = None) -> CaseInfo:
        return await self.runtime.cases.create(
            user_id=person.id,
            request_id=request_id or uuid.uuid4(),
            area="support",
            text=f"Anfrage {MARKER}",
        )

    async def executed(self, person: Person) -> CaseInfo:
        case = await self.case_of(person)
        await self.step()
        await self.decide(case)
        await self.step()
        return case

    async def unclear(self, person: Person) -> CaseInfo:
        async def fail() -> None:
            raise WriteOutcomeUnknownError

        self.writer.before = fail
        case = await self.executed(person)
        self.writer.before = None
        assert (await self.case(case)).status == "unclear"
        return case

    async def request(self, person: Person) -> JobInfo:
        job = await self.service.request_erasure(person.email)
        assert job is not None
        return job

    async def process(self, job: JobInfo) -> JobInfo:
        await self.service.process_erasures(self.runtime.delete_case)
        current = await self.service.get_job(job.id)
        assert current is not None
        return current

    async def rows(self, statement: str, **values: Any) -> list[tuple[Any, ...]]:
        async with self.database.transaction() as session:
            return [tuple(row) for row in await session.execute(text(statement), values)]

    async def count(self, table: str) -> int:
        async with self.database.transaction() as session:
            query = text(f"SELECT count(*) FROM {table}")  # noqa: S608
            return int((await session.execute(query)).scalar_one())

    async def is_gone(self, case: CaseInfo) -> bool:
        async with self.database.transaction() as session:
            query = text("SELECT count(*) FROM workflows.cases WHERE id = :id")
            rows = (await session.execute(query, {"id": case.id})).scalar_one()
        return rows == 0 and await self.approvals.list_for_case(case.id, DECIDER) == []


@pytest.fixture
async def world(
    database: Database, migrated: Settings, service: AuthService
) -> AsyncIterator[Privacy]:
    world = Privacy(database, migrated, service)
    await world.launch()
    yield world
    for data_type in RETENTION_TYPES:
        await world.service.set_retention_days(None, data_type=data_type)
    await world.engine.shutdown()


_ARTICLE = (
    "INSERT INTO knowledge.articles (id, title, text, public, roles, areas, version, archived,"
    " updated_by, updated_at) VALUES (:id, 'T', 'x', true, '{}', '{}', :version, :archived,"
    " :user, now() - make_interval(days => :age))"
)
_VERSION = (
    "INSERT INTO knowledge.article_versions (article_id, version, action, title, text, public,"
    " roles, areas, archived, changed_by, changed_at) VALUES (:id, :version, 'edit', 'T', 'x',"
    " true, '{}', '{}', false, :user, now() - make_interval(days => :age))"
)


async def _article(
    owner: Database, *, archived_days: int | None, versions: dict[int, int]
) -> uuid.UUID:
    """An article with versions {number: age in days}; the highest number is the current one."""
    article_id, user = uuid.uuid4(), uuid.uuid4()
    age = archived_days if archived_days is not None else 0
    async with owner.transaction() as session:
        values = {"id": article_id, "version": max(versions), "user": user, "age": age}
        await session.execute(text(_ARTICLE), values | {"archived": archived_days is not None})
        for number, days in versions.items():
            values = {"id": article_id, "version": number, "user": user, "age": days}
            await session.execute(text(_VERSION), values)
    return article_id


async def _versions(world: Privacy, article_id: uuid.UUID) -> list[int]:
    async with world.database.transaction() as session:
        query = text(
            "SELECT version FROM knowledge.article_versions WHERE article_id = :id ORDER BY 1"
        )
        return list((await session.execute(query, {"id": article_id})).scalars())


async def test_articles_and_settings_history_follow_their_own_periods(
    world: Privacy, owner_database: Database
) -> None:
    # Decision 0049: old versions go, the current one stays; archived articles go completely.
    live = await _article(owner_database, archived_days=None, versions={1: 60, 2: 50, 3: 45})
    young = await _article(owner_database, archived_days=None, versions={1: 40, 2: 1})
    gone = await _article(owner_database, archived_days=40, versions={1: 60, 2: 40})
    kept = await _article(owner_database, archived_days=5, versions={1: 40, 2: 5})
    async with owner_database.transaction() as session:
        for days in (40, 1):
            await session.execute(
                text(
                    "INSERT INTO config.changes (id, key, action, old_value, new_value,"
                    " changed_at) VALUES (gen_random_uuid(), 'ticket_system', 'set', '', '',"
                    " now() - make_interval(days => :days))"
                ),
                {"days": days},
            )
    await world.service.set_retention_days(30, data_type=ARTICLES)
    await world.service.set_retention_days(30, data_type=SETTINGS_HISTORY)

    assert await world.service.run_retention_if_due(world.runtime.delete_case) is True
    assert await _versions(world, live) == [3]
    assert await _versions(world, young) == [2]
    assert await _versions(world, gone) == []
    assert await _versions(world, kept) == [2]
    assert await world.count("knowledge.articles") == 3
    # The old entry went; the young one and the two of the periods just set stayed.
    assert await world.count("config.changes") == 3
    async with world.database.transaction() as session:
        query = text(
            "SELECT deleted_article_versions, deleted_setting_changes FROM privacy.retention_runs"
        )
        assert tuple((await session.execute(query)).one()) == (6, 1)


# ----- export -------------------------------------------------------------------------


async def test_the_own_start_page_is_exported_and_erased(world: Privacy) -> None:
    person = await world.person()
    tile = Tile(id="waiting", x=0, y=0, w=6, h=4)
    await DashboardService(world.database).save_layout(person.id, ("employee",), [tile])
    exported = await world.service.export_person(person.email)
    assert exported is not None
    start_page = exported["start_page"]
    assert isinstance(start_page, dict)
    assert start_page["tiles"] == [{"id": "waiting", "x": 0, "y": 0, "w": 6, "h": 4}]
    done = await world.process(await world.request(person))
    assert done.status == "done"
    assert await world.count("dashboard.user_layouts") == 0


async def test_export_covers_all_modules_but_not_the_content_of_others(world: Privacy) -> None:
    person, other = await world.person(), await world.person()
    own, foreign = await world.executed(person), await world.case_of(other)
    await world.step()
    approval = await world.approval(foreign)
    decision = Decision(kind="reject", fingerprint=approval.fingerprint)
    await world.approvals.decide(approval.id, person.decider, decision)
    await world.request(person)

    exported = await world.service.export_person(person.email)
    assert exported is not None
    data: dict[str, Any] = json.loads(json.dumps(exported, default=str))
    assert data["account"]["user"]["email"] == person.email
    assert [case["id"] for case in data["cases"]] == [str(own.id)]
    assert MARKER in data["cases"][0]["request_text"]
    assert data["approvals"][0]["execution"]["external_id"] == "T-1"
    (entry,) = data["decisions_for_others"]
    assert (entry["case_id"], entry["status"]) == (str(foreign.id), "rejected")
    assert "proposed_args" not in entry
    # The whole history of the own case, but only the own action in the case of another person.
    own_events = [event for event in data["events"] if event["case_id"] == str(own.id)]
    assert [(event["kind"], event["code"]) for event in own_events] == await world.events(own)
    assert len(own_events) == 8
    assert [
        (event["kind"], event["actor_user_id"])
        for event in data["events"]
        if event["case_id"] == str(foreign.id)
    ] == [("approval.decided", str(person.id))]
    assert {event["actor_user_id"] for event in own_events} == {str(person.id), None}
    assert str(DECIDER.user_id) not in json.dumps(data)
    assert data["erasure_job"]["status"] == "open"
    assert str(other.id) not in json.dumps(data)
    assert await world.service.export_person("unknown@beispiel.test") is None


# ----- erasure ------------------------------------------------------------------------


async def test_erasure_deletes_everything_except_events_without_content(world: Privacy) -> None:
    person, other = await world.person(), await world.person()
    own, foreign = await world.executed(person), await world.case_of(other)
    await world.step()
    foreign_approval = await world.approval(foreign)
    decision = Decision(kind="approve", fingerprint=foreign_approval.fingerprint)
    await world.approvals.decide(foreign_approval.id, person.decider, decision)
    own_approval = await world.approval(own)
    events_before = await world.events(own)
    async with world.database.transaction() as session:
        for owner in (person.id, other.id):
            await session.execute(
                text(
                    "INSERT INTO channels.conversations (id, channel, owner_id, area, title)"
                    " VALUES (gen_random_uuid(), 'web', :owner, 'support', :title)"
                ),
                {"owner": owner, "title": MARKER},
            )

    job = await world.request(person)
    assert await world.request(person) == job
    done = await world.process(job)
    assert (done.status, done.code) == ("done", None)
    assert await world.is_gone(own)
    assert set(world.engine.deleted) == {
        propose_id(own.id),
        intake_id(own.id),
        execute_id(own_approval.id),
    }
    assert await world.auth.get_user_info(person.id) is None
    assert await world.service.request_erasure(person.email) is None
    async with world.database.transaction() as session:
        query = text("SELECT count(*) FROM privacy.erasure_jobs WHERE user_id IS NOT NULL")
        assert (await session.execute(query)).scalar_one() == 0

    assert await world.events(own) == [*events_before, ("case.deleted", "person")]
    assert MARKER not in str(await world.audit.list_events(own.id, ["support"]))
    # Conversations of the person are gone, those of others remain.
    async with world.database.transaction() as session:
        query = text("SELECT owner_id FROM channels.conversations")
        assert list((await session.execute(query)).scalars()) == [other.id]
    # The case of another person remains, with the decision.
    assert (await world.approval(foreign)).decided_by == person.id
    assert (await world.case(foreign)).requested_by == other.id


async def test_unclear_execution_blocks_the_whole_erasure(world: Privacy) -> None:
    person = await world.person()
    finished, unclear = await world.executed(person), await world.unclear(person)
    job = await world.request(person)
    blocked = await world.process(job)
    assert (blocked.status, blocked.code) == ("open", BLOCKED_BY_EXECUTION)
    for case in (finished, unclear):
        assert MARKER in (await world.case(case)).request_text
    assert await world.auth.get_user_info(person.id) is not None
    with pytest.raises(CaseDeletionBlockedError):
        await world.runtime.delete_case(unclear.id, "person")

    await world.sql("UPDATE approvals.executions SET deadline_at = clock_timestamp()")
    request = ResolutionRequest(resolution="not_executed", reason="checked")
    await world.approvals.resolve((await world.approval(unclear)).id, DECIDER, request)
    assert (await world.process(job)).status == "done"
    assert await world.is_gone(finished)
    assert await world.is_gone(unclear)


async def test_open_requests_are_withdrawn_while_another_case_blocks_the_erasure(
    world: Privacy,
) -> None:
    person = await world.person()
    unclear = await world.unclear(person)
    pending, approved = await world.case_of(person), await world.case_of(person)
    await world.step()
    await world.decide(approved)
    open_approval = await world.approval(pending)
    writes = len(world.writer.writes)

    job = await world.request(person)
    for _ in range(2):
        assert (await world.process(job)).code == BLOCKED_BY_EXECUTION
    for _ in range(2):
        await world.step()
    decision = Decision(kind="approve", fingerprint=open_approval.fingerprint)
    with pytest.raises(ApprovalConflictError):
        await world.approvals.decide(open_approval.id, DECIDER, decision)
    assert len(world.writer.writes) == writes
    assert (await world.events(pending)).count(("approval.cancelled", "withdrawn")) == 1
    assert (await world.events(approved)).count(("execution.blocked", "withdrawn")) == 1
    for case in (pending, approved):
        # Nothing is deleted yet.
        current = await world.case(case)
        assert (current.status, MARKER in current.request_text) == ("needs_human", True)

    await world.sql("UPDATE approvals.executions SET deadline_at = clock_timestamp()")
    request = ResolutionRequest(resolution="not_executed", reason="checked")
    await world.approvals.resolve((await world.approval(unclear)).id, DECIDER, request)
    assert (await world.process(job)).status == "done"
    for case in (unclear, pending, approved):
        assert await world.is_gone(case)
    assert len(world.writer.writes) == writes


async def test_running_execution_blocks_the_erasure(world: Privacy) -> None:
    person = await world.person()
    case = await world.case_of(person)
    await world.step()
    await world.decide(case)
    started, finish = asyncio.Event(), asyncio.Event()

    async def wait() -> None:
        started.set()
        await finish.wait()

    world.writer.before = wait
    await world.runtime.dispatch_once()
    await started.wait()
    job = await world.request(person)
    assert (await world.process(job)).code == BLOCKED_BY_EXECUTION
    assert MARKER in (await world.case(case)).request_text
    finish.set()
    await world.step()
    assert (await world.process(job)).status == "done"
    assert len(world.writer.writes) == 1


@pytest.mark.parametrize("approved", [False, True])
async def test_open_approvals_are_withdrawn_and_never_executed(
    world: Privacy, approved: bool
) -> None:
    person = await world.person()
    case = await world.case_of(person)
    await world.step()
    approval = await world.approval(case)
    if approved:
        await world.decide(case)
    assert (await world.process(await world.request(person))).status == "done"
    assert ("approval.cancelled", "case_deleted") in await world.events(case)

    decision = Decision(kind="approve", fingerprint=approval.fingerprint)
    with pytest.raises(ApprovalNotFoundError):
        await world.approvals.decide(approval.id, DECIDER, decision)
    assert await world.runtime._execute_once(approval.id) == "deleted"
    await world.step()
    assert world.writer.writes == []
    assert world.engine.tasks == {}


async def test_deletion_and_execution_at_the_same_time_never_lose_a_write(
    world: Privacy,
) -> None:
    for _ in range(10):
        person = await world.person()
        case = await world.case_of(person)
        await world.step()
        approval = await world.decide(case)
        writes = len(world.writer.writes)
        execution, deletion = await asyncio.gather(
            world.runtime._execute_once(approval.id),
            world.runtime.delete_case(case.id, "person"),
            return_exceptions=True,
        )
        wrote = len(world.writer.writes) - writes
        kinds = [kind for kind, _ in await world.events(case)]
        # Either the approval was gone, or the write is recorded in the history.
        assert (execution, wrote) in {("deleted", 0), ("executed", 1)}
        assert kinds.count("execution.started") == wrote
        assert kinds.count("execution.executed") == wrote
        assert deletion is None or isinstance(deletion, CaseDeletionBlockedError)


async def test_an_execution_that_waits_for_a_deletion_writes_nothing(world: Privacy) -> None:
    """The deletion has the lock first. The test above usually covers the other order."""
    case = await world.case_of(await world.person())
    await world.step()
    approval = await world.decide(case)

    async def waits_for_lock() -> bool:
        query = text(
            "SELECT count(*) FROM pg_stat_activity"
            " WHERE datname = current_database() AND wait_event_type = 'Lock'"
        )
        async with world.database.transaction() as session:
            return bool((await session.execute(query)).scalar_one())

    async with world.database.transaction() as session:
        await world.approvals.delete_for_case(session, case.id)
        execution = asyncio.create_task(world.runtime._execute_once(approval.id))
        await wait_until(waits_for_lock)
    assert await execution == "deleted"
    assert world.writer.writes == []
    assert "execution.started" not in [kind for kind, _ in await world.events(case)]


# ----- interruptions ------------------------------------------------------------------


async def test_interrupted_deletion_continues_without_showing_the_case(world: Privacy) -> None:
    person = await world.person()
    case = await world.executed(person)
    job = await world.request(person)
    world.engine.failing_deletes = 2
    for _ in range(2):
        assert (await world.process(job)).status == "open"
    assert await world.count("approvals.approvals") == 0
    async with world.database.transaction() as session:
        row = (
            await session.execute(
                text("SELECT status, request_text, answer_text FROM workflows.cases")
            )
        ).one()
    assert tuple(row) == ("deleting", "", None)
    with pytest.raises(CaseNotFoundError):
        await world.case(case)
    assert await world.runtime.cases.list_cases(["support"]) == []
    assert await world.auth.get_user_info(person.id) is not None

    assert (await world.process(job)).status == "done"
    assert await world.is_gone(case)
    assert (await world.events(case)).count(("case.deleted", "person")) == 1


async def test_the_dispatcher_also_finishes_an_interrupted_deletion(world: Privacy) -> None:
    first, second = await world.person(), await world.person()
    case, other = await world.executed(first), await world.case_of(second)
    world.engine.failing_deletes = 2
    with pytest.raises(OSError, match="not reachable"):
        await world.runtime.delete_case(case.id, "retention")
    # The failing deletion does not stop the other case.
    await world.runtime.dispatch_once()
    await world.engine.finish()
    assert not await world.is_gone(case)
    assert (await world.case(other)).status == "waiting"
    await world.runtime.dispatch_once()
    assert await world.is_gone(case)


async def test_restart_after_the_account_is_deleted(
    world: Privacy, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = await world.person()
    job = await world.request(person)
    delete_person = world.auth.delete_person

    async def crash(email: str) -> bool:
        await delete_person(email)
        raise OSError("crash")

    with monkeypatch.context() as patch:
        patch.setattr(world.auth, "delete_person", crash)
        assert (await world.process(job)).status == "deleting_account"
    assert (await world.process(job)).status == "done"


async def test_cases_created_during_the_erasure_are_deleted_too(
    world: Privacy, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = await world.person()
    job = await world.request(person)
    delete_person, created = world.auth.delete_person, []

    async def create_case_first(email: str) -> bool:
        created.append(await world.case_of(person))
        return await delete_person(email)

    monkeypatch.setattr(world.auth, "delete_person", create_case_first)
    assert (await world.process(job)).status == "done"
    assert await world.is_gone(created[0])


async def test_a_request_that_passed_the_login_is_stored_before_the_erasure_ends(
    world: Privacy,
) -> None:
    person = await world.person()
    job = await world.request(person)
    async with world.service.keep_account(person.id):
        erasure = asyncio.create_task(world.process(job))
        await asyncio.sleep(0.5)
        assert not erasure.done()
        case = await world.case_of(person)
    assert (await erasure).status == "done"
    assert await world.is_gone(case)
    with pytest.raises(AccountNotAvailableError):
        async with world.service.keep_account(person.id):
            pytest.fail("the account is gone")


async def test_a_blocked_erasure_finishes_after_the_account_is_deleted(
    world: Privacy, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = await world.person()
    job = await world.request(person)
    delete_person, created = world.auth.delete_person, []

    async def create_unclear_case_first(email: str) -> bool:
        created.append(await world.unclear(person))
        return await delete_person(email)

    monkeypatch.setattr(world.auth, "delete_person", create_unclear_case_first)
    for _ in range(3):
        blocked = await world.process(job)
        assert (blocked.status, blocked.code) == ("open", BLOCKED_BY_EXECUTION)
        assert await world.auth.get_display_name(person.id) is None
    await world.sql("UPDATE approvals.executions SET deadline_at = clock_timestamp()")
    request = ResolutionRequest(resolution="not_executed", reason="checked")
    await world.approvals.resolve((await world.approval(created[0])).id, DECIDER, request)
    assert (await world.process(job)).status == "done"
    assert await world.is_gone(created[0])


async def test_inactive_account_is_not_reported_as_deleted(world: Privacy) -> None:
    person = await world.person()
    await world.sql("UPDATE auth.users SET is_active = false WHERE id = :id", id=person.id)
    job = await world.process(await world.request(person))
    assert (job.status, job.code) == ("open", ACCOUNT_NOT_ACTIVE)
    await world.sql("UPDATE auth.users SET is_active = true WHERE id = :id", id=person.id)
    assert (await world.process(job)).status == "done"


async def test_a_failed_account_deletion_is_never_reported_as_done(
    world: Privacy, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = await world.person()
    job = await world.request(person)

    async def fail(_email: str) -> bool:
        raise OSError("not reachable")

    with monkeypatch.context() as patch:
        patch.setattr(world.auth, "delete_person", fail)
        assert (await world.process(job)).status == "deleting_account"
    await world.sql("UPDATE auth.users SET is_active = false WHERE id = :id", id=person.id)
    waiting = await world.process(job)
    assert (waiting.status, waiting.code) == ("open", ACCOUNT_NOT_ACTIVE)
    await world.sql("UPDATE auth.users SET is_active = true WHERE id = :id", id=person.id)
    assert (await world.process(job)).status == "done"
    assert await world.auth.get_display_name(person.id) is None


async def test_a_second_request_during_the_erasure_also_finishes(
    world: Privacy, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first job ends after the second command has found the account."""
    person = await world.person()
    first = await world.request(person)
    find_user = world.service._find_user

    async def find_then_finish_first(email: str) -> Any:
        found = await find_user(email)
        assert (await world.process(first)).status == "done"
        return found

    with monkeypatch.context() as patch:
        patch.setattr(world.service, "_find_user", find_then_finish_first)
        second = await world.request(person)
    assert second.id != first.id
    assert (await world.process(second)).status == "done"


async def test_one_failing_job_does_not_stop_the_others(
    world: Privacy, monkeypatch: pytest.MonkeyPatch
) -> None:
    failing, working = await world.person(), await world.person()
    case = await world.case_of(failing)
    first, second = await world.request(failing), await world.request(working)
    delete_case = world.runtime.delete_case

    async def fail_once(case_id: uuid.UUID, code: str) -> None:
        if case_id == case.id:
            raise OSError("not reachable")
        await delete_case(case_id, code)

    monkeypatch.setattr(world.runtime, "delete_case", fail_once)
    assert (await world.process(first)).status == "open"
    assert (await world.process(second)).status == "done"


async def test_request_id_of_a_deleted_case_cannot_be_reused(world: Privacy) -> None:
    person, request_id = await world.person(), uuid.uuid4()
    case = await world.case_of(person, request_id)
    await world.runtime.delete_case(case.id, "retention")
    await world.runtime.delete_case(case.id, "retention")
    with pytest.raises(CaseConflictError):
        await world.case_of(person, request_id)
    assert await world.is_gone(case)


# ----- retention ----------------------------------------------------------------------


async def _age(world: Privacy, case: CaseInfo, days: int) -> None:
    await world.sql(
        "UPDATE workflows.cases SET closed_at = closed_at - make_interval(days => :days)"
        " WHERE id = :id",
        days=days,
        id=case.id,
    )


async def test_without_a_period_only_expired_sessions_are_deleted(world: Privacy) -> None:
    assert await world.service.get_retention_days() is None
    person = await world.person()
    case = await world.executed(person)
    await _age(world, case, 5000)
    await world.auth.authenticate(person.email, PASSWORD)
    await world.sql("UPDATE auth.sessions SET absolute_expires_at = now() - interval '1 day'")

    assert await world.service.run_retention_if_due(world.runtime.delete_case) is True
    assert await world.count("auth.sessions") == 0
    assert (await world.case(case)).status == "completed"
    assert await world.service.run_retention_if_due(world.runtime.delete_case) is False


async def test_only_closed_cases_older_than_the_period_are_deleted(world: Privacy) -> None:
    person = await world.person()
    old, recent = await world.executed(person), await world.executed(person)
    unclear, waiting = await world.unclear(person), await world.case_of(person)
    await world.step()
    await _age(world, old, 31)
    await _age(world, recent, 29)
    await world.sql("UPDATE workflows.cases SET created_at = created_at - interval '1 year'")
    await world.service.set_retention_days(30)

    assert await world.service.run_retention_if_due(world.runtime.delete_case) is True
    assert await world.is_gone(old)
    assert (await world.events(old))[-1] == ("case.deleted", "retention")
    for case, status in ((recent, "completed"), (unclear, "unclear"), (waiting, "waiting")):
        assert (await world.case(case)).status == status
    assert await world.auth.get_user_info(person.id) is not None


async def test_interrupted_run_is_repeated_on_the_same_day(world: Privacy) -> None:
    person = await world.person()
    cases = [await world.executed(person) for _ in range(2)]
    for case in cases:
        await _age(world, case, 2)
    await world.service.set_retention_days(1)
    world.engine.failing_deletes = 1
    with pytest.raises(OSError, match="not reachable"):
        await world.service.run_retention_if_due(world.runtime.delete_case)
    assert await world.service.run_retention_if_due(world.runtime.delete_case) is True
    await world.runtime.dispatch_once()
    for case in cases:
        assert await world.is_gone(case)
    assert await world.service.run_retention_if_due(world.runtime.delete_case) is False


async def test_totals_of_an_interrupted_run_are_kept(world: Privacy) -> None:
    person = await world.person()
    cases = [await world.executed(person) for _ in range(3)]
    for case in cases:
        await _age(world, case, 2)
    await world.auth.authenticate(person.email, PASSWORD)
    await world.sql("UPDATE auth.sessions SET absolute_expires_at = now() - interval '1 day'")
    await world.service.set_retention_days(1)
    calls = 0

    async def fail_on_second(case_id: uuid.UUID, code: str) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("not reachable")
        await world.runtime.delete_case(case_id, code)

    with pytest.raises(OSError, match="not reachable"):
        await world.service.run_retention_if_due(fail_on_second)
    assert await world.service.run_retention_if_due(fail_on_second) is True
    async with world.database.transaction() as session:
        query = text("SELECT deleted_cases, deleted_sessions FROM privacy.retention_runs")
        assert tuple((await session.execute(query)).one()) == (3, 1)


@pytest.mark.parametrize("new_days", [None, 100])
async def test_a_changed_period_stops_the_current_run(world: Privacy, new_days: int | None) -> None:
    person = await world.person()
    cases = [await world.executed(person) for _ in range(3)]
    for case in cases:
        await _age(world, case, 2)
    await world.service.set_retention_days(1)

    async def change_after_first(case_id: uuid.UUID, code: str) -> None:
        await world.runtime.delete_case(case_id, code)
        await world.service.set_retention_days(new_days)

    assert await world.service.run_retention_if_due(change_after_first) is False
    assert await world.service.run_retention_if_due(world.runtime.delete_case) is True
    assert [await world.is_gone(case) for case in cases] == [True, False, False]


async def test_a_period_must_be_at_least_one_day(world: Privacy) -> None:
    with pytest.raises(IntegrityError):
        await world.service.set_retention_days(0)


async def test_the_runtime_works_in_the_background_and_survives_errors(
    world: Privacy, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = await world.person()
    job = await world.request(person)
    run, calls = world.service.run_retention_if_due, 0

    async def flaky(delete_case: Any) -> bool:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("not reachable")
        return await run(delete_case)

    monkeypatch.setattr(world.service, "run_retention_if_due", flaky)
    runtime = PrivacyRuntime(world.service, world.runtime.delete_case, 0.05)
    await runtime.start()

    async def finished() -> bool:
        current = await world.service.get_job(job.id)
        return calls >= 2 and current is not None and current.status == "done"

    try:
        await wait_until(finished)
    finally:
        await runtime.stop()


# ----- command line -------------------------------------------------------------------


def _cli(settings: Settings, module: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", module, *args],
        env={**os.environ, "DB_NAME": settings.db_name, "APP_ENV": "test"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


async def test_command_line(world: Privacy, migrated: Settings) -> None:
    person = await world.person()

    async def run(*args: str, module: str = "app.privacy.cli") -> tuple[int, str]:
        result = await asyncio.to_thread(_cli, migrated, module, *args)
        return result.returncode, result.stdout

    code, output = await run("export-person", "--email", person.email)
    assert (code, json.loads(output)["account"]["user"]["id"]) == (0, str(person.id))
    assert (await run("export-person", "--email", "unknown@beispiel.test"))[0] == 1

    assert (await run("delete-person", "--email", person.email))[0] == 2
    assert await world.count("privacy.erasure_jobs") == 0
    # Without the API, nothing is deleted and no success is reported.
    waiting = ("delete-person", "--email", person.email, "--yes", "--wait-seconds", "1")
    code, output = await run(*waiting)
    assert code == 1
    assert "not finished yet" in output
    assert person.email not in output
    assert await world.auth.get_user_info(person.id) is not None

    off = (
        "closed cases: no automatic deletion\n"
        "articles: no automatic deletion\n"
        "history of the settings: no automatic deletion\n"
        "closed mail cases: no automatic deletion\n"
    )
    assert (await run("show-retention")) == (0, off)
    mails = await run("set-retention", "--type", "mails", "--days", "60")
    assert "closed mail cases: deleted 60 days after closing" in mails[1]
    assert await world.service.get_retention_days(MAILS) == 60
    await run("set-retention", "--type", "mails", "--none")
    articles = await run("set-retention", "--type", "articles", "--days", "90")
    assert "articles: versions deleted after 90 days" in articles[1]
    assert await world.service.get_retention_days(ARTICLES) == 90
    assert (
        "articles: no automatic deletion"
        in (await run("set-retention", "--type", "articles", "--none"))[1]
    )
    assert (await run("set-retention", "--type", "files", "--days", "30"))[0] == 2
    assert "deleted 30 days" in (await run("set-retention", "--days", "30"))[1]
    assert "no automatic deletion" in (await run("set-retention", "--none"))[1]
    assert (await run("set-retention", "--days", "0"))[0] == 2
    # The old commands only covered the account.
    for command in ("export-person", "delete-person"):
        assert (await run(command, "--email", person.email, module="app.auth.cli"))[0] == 2


async def test_invoices_are_exported_and_deleted_with_the_person(world: Privacy) -> None:
    from tests import invoice_samples as samples  # noqa: PLC0415

    person = await world.person()
    invoice = await world.runtime.invoices.create(
        user_id=person.id,
        request_id=uuid.uuid4(),
        file_name="rechnung.xml",
        content=samples.ubl(samples.PO_4007),
    )
    exported = await world.service.export_person(person.email)
    assert exported is not None
    data: dict[str, Any] = json.loads(json.dumps(exported, default=str))
    (entry,) = data["invoices"]
    assert (entry["case_id"], entry["file_name"]) == (str(invoice.id), "rechnung.xml")
    assert "content" not in entry

    job = await world.request(person)
    assert (await world.process(job)).status == "done"
    assert await world.is_gone(invoice)
    async with world.database.transaction() as session:
        left = await session.scalar(
            text("SELECT count(*) FROM workflows.invoices WHERE case_id = :id"), {"id": invoice.id}
        )
    assert left == 0


# ----- senders of mails (decision 0060) ---------------------------------------------------


class FakeMailIndex:
    """The mails of senders in the index; `forget` removes them, as the next sync would."""

    def __init__(self) -> None:
        self.mails: dict[str, list[dict[str, str]]] = {}
        self.forgotten: list[str] = []

    async def export(self, address: str) -> list[dict[str, str]]:
        return self.mails.get(address.strip().lower(), [])

    async def forget(self, address: str) -> None:
        self.forgotten.append(address.strip().lower())
        self.mails.pop(address.strip().lower(), None)


def _mail(number: str, sender: str) -> Message:
    return Message(
        source_system="mock-mail",
        external_id=number,
        synced_at=datetime.now(UTC),
        status="received",
        sender=sender,
        recipients=("postfach@agent.beispiel.test",),
        cc=(),
        subject=f"Frage {MARKER}",
        text="Wann kommt die Ware?",
        created_at=datetime.now(UTC),
        thread_id=number,
        in_reply_to=None,
        bulk=False,
        labels=(),
        attachments=(),
    )


def _with_index(world: Privacy) -> FakeMailIndex:
    index = FakeMailIndex()
    world.service = PrivacyService(world.database, world.auth, world.audit, world.approvals, index)
    return index


async def _mail_case(world: Privacy, sender: str) -> uuid.UUID:
    number = f"M-{uuid.uuid4().hex[:12]}"
    assert await world.runtime.invoices.suggest_reply(_mail(number, sender))
    rows = await world.rows(
        "SELECT case_id FROM workflows.mail_cases WHERE message_id = :number", number=number
    )
    ((case_id,),) = rows
    return uuid.UUID(str(case_id))


async def test_a_sender_of_mails_is_exported_and_erased_without_an_account(
    world: Privacy,
) -> None:
    index = _with_index(world)
    sender = f"{uuid.uuid4().hex}@kunde.beispiel.test"
    other = f"{uuid.uuid4().hex}@kunde.beispiel.test"
    case_id = await _mail_case(world, sender.upper())
    kept = await _mail_case(world, other)
    index.mails[sender] = [{"source": "mails", "external_id": "M-1", "text": "Wann?"}]
    # The contact entry of the address and its history (decision 0063); the domain is no one's.
    contacts = ContactService(world.database)
    entry = await contacts.create(
        pattern=sender.upper(),
        level="public",
        customer_id=None,
        customer_name=None,
        changed_by=None,
    )
    await contacts.update(
        entry.id,
        level="own",
        customer_id="K-1001",
        customer_name="Firma",
        expected_version=1,
        changed_by=None,
    )
    domain = f"@{uuid.uuid4().hex}.beispiel.test"
    await contacts.create(
        pattern=domain, level="blocked", customer_id=None, customer_name=None, changed_by=None
    )

    exported = await world.service.export_person(sender)
    assert exported is not None
    assert set(exported) == {"mailbox"}
    mailbox = cast("dict[str, Any]", exported["mailbox"])
    assert [case["id"] for case in mailbox["cases"]] == [case_id]
    assert mailbox["knowledge_mails"] == index.mails[sender]
    assert mailbox["contact"]["entry"]["customer_id"] == "K-1001"
    assert [c["action"] for c in mailbox["contact"]["history"]] == ["create", "update"]

    job = await world.service.request_mail_erasure(sender)
    assert job is not None
    again = await world.service.request_mail_erasure(f"  {sender.upper()} ")
    assert again is not None
    assert again.id == job.id
    done = await world.process(job)
    assert (done.status, done.code) == ("done", None)
    assert await world.rows("SELECT 1 FROM workflows.cases WHERE id = :id", id=case_id) == []
    assert await world.rows("SELECT 1 FROM workflows.cases WHERE id = :id", id=kept) != []
    assert index.forgotten == [sender]
    rows = await world.rows(
        "SELECT mail_sender FROM privacy.erasure_jobs WHERE id = :id", id=job.id
    )
    assert rows == [(None,)]
    assert await world.service.export_person(sender) is None
    assert await world.service.request_mail_erasure(sender) is None
    patterns = {c.pattern for c in await contacts.entries()} | {
        c.pattern for c in await contacts.history(500)
    }
    assert sender not in patterns
    assert domain in patterns


async def test_only_a_contact_entry_is_enough_for_export_and_erasure(world: Privacy) -> None:
    _with_index(world)
    sender = f"{uuid.uuid4().hex}@kunde.beispiel.test"
    contacts = ContactService(world.database)
    await contacts.create(
        pattern=sender, level="blocked", customer_id=None, customer_name=None, changed_by=None
    )
    exported = await world.service.export_person(sender)
    assert exported is not None
    assert cast("dict[str, Any]", exported["mailbox"])["contact"]["entry"]["level"] == "blocked"
    job = await world.service.request_mail_erasure(sender)
    assert job is not None
    assert (await world.process(job)).status == "done"
    assert await world.service.export_person(sender) is None


async def test_closed_mail_cases_follow_their_own_period(world: Privacy) -> None:
    _with_index(world)
    mail = await _mail_case(world, f"{uuid.uuid4().hex}@kunde.beispiel.test")
    person = await world.person()
    other = await world.executed(person)
    for case_id in (mail, other.id):
        await world.sql(
            "UPDATE workflows.cases SET status = 'completed', code = 'answered',"
            " closed_at = now() - interval '40 days' WHERE id = :id",
            id=case_id,
        )
    await world.service.set_retention_days(30, data_type=MAILS)

    assert await world.service.run_retention_if_due(world.runtime.delete_case) is True
    assert await world.rows("SELECT 1 FROM workflows.cases WHERE id = :id", id=mail) == []
    # The period of the other cases is off: they stay.
    assert (await world.case(other)).status == "completed"
