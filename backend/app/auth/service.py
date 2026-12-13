"""Authentication logic of the auth module. Other modules use it via app.auth.interface only."""

import asyncio
import hashlib
import hmac
import logging
import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import passwords, totp
from app.auth.crypto import SecretBox
from app.auth.models import Area, RecoveryCode, Role, User, UserArea, UserRole, UserSession
from app.auth.throttle import AccountAddressLock, LoginThrottle
from app.auth.types import (
    AREA_FINANCE,
    AREA_SUPPORT,
    ROLE_ACCOUNTING,
    ROLE_ADMIN,
    ROLE_EMPLOYEE,
    ROLE_MANAGEMENT,
    InvalidCredentialsError,
    InvalidSecondFactorError,
    InvalidSetupCodeError,
    NewSession,
    SessionInfo,
    SessionStageError,
    SetupCode,
    Stage,
    TotpEnabled,
    TotpSetup,
    UnknownReferenceError,
    UserExistsError,
    UserInfo,
)
from app.core.db import Database
from app.core.settings import Settings

log = logging.getLogger("app.auth")

_TOUCH_INTERVAL: Final = timedelta(minutes=1)
_MAX_FACTOR_ATTEMPTS: Final = 5
_HASH_CONCURRENCY: Final = 4  # Argon2 uses 64 MiB per hash; cap parallel hashing (RAM, CPU)

# Test users for local development only (fictitious, reserved TLD .test).
TEST_USERS: Final[tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...]] = (
    (
        "leitung@beispiel.test",
        "Testnutzer Leitung",
        (ROLE_MANAGEMENT, ROLE_ADMIN),
        (AREA_SUPPORT, AREA_FINANCE),
    ),
    ("buchhaltung@beispiel.test", "Testnutzer Buchhaltung", (ROLE_ACCOUNTING,), (AREA_FINANCE,)),
    ("mitarbeiter@beispiel.test", "Testnutzer Mitarbeiter", (ROLE_EMPLOYEE,), (AREA_SUPPORT,)),
)


def _now() -> datetime:
    return datetime.now(UTC)


def _sha256(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


def _totp_aad(user_id: uuid.UUID) -> bytes:
    return b"totp:" + user_id.bytes


def _setup_code_matches(user: User, code: str, now: datetime) -> bool:
    expected, expires_at = user.setup_code_hash, user.setup_code_expires_at
    if expected is None or expires_at is None or expires_at <= now:
        return False
    return hmac.compare_digest(expected, _sha256(totp.normalize_recovery_code(code)))


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _session_info(row: UserSession) -> SessionInfo:
    stage: Stage
    if row.stage == "authenticated":
        stage = "authenticated"
    elif row.stage == "totp_required":
        stage = "totp_required"
    else:
        stage = "totp_setup_required"
    return SessionInfo(id=row.id, user_id=row.user_id, stage=stage, csrf_token=row.csrf_token)


class AuthService:
    """Facade used by the API, the CLI and (later) other modules via app.auth.interface."""

    def __init__(self, db: Database, settings: Settings) -> None:
        self._db = db
        self._settings = settings
        self._box = SecretBox(settings.read_secret("totp_encryption_key").get_secret_value())
        self._hash_slots = asyncio.Semaphore(_HASH_CONCURRENCY)
        # Checked by the API before a password or code is looked at (milestone 9).
        self.throttle = LoginThrottle(
            settings.login_ip_free_failures,
            settings.login_ip_max_wait_seconds,
            settings.login_ip_forget_minutes * 60,
        )
        self._address_lock = AccountAddressLock(
            settings.login_max_failures,
            settings.login_lock_minutes * 60,
            settings.login_ip_forget_minutes * 60,
        )

    async def _hash_work[**P, T](self, fn: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
        """Run Argon2 work in a thread, at most _HASH_CONCURRENCY at a time."""
        async with self._hash_slots:
            return await asyncio.to_thread(fn, *args, **kwargs)

    def _is_locked(self, user: User, now: datetime) -> bool:
        return user.locked_until is not None and user.locked_until > now

    # ----- password login -------------------------------------------------------------

    async def authenticate(
        self, email: str, password: str, address: str | None = None
    ) -> NewSession:
        """Check the password and open a pre-auth session for the second factor."""
        now = _now()
        account = normalize_email(email)
        closed = self._address_lock.is_locked(account, address)
        outcome: NewSession | None = None
        async with self._db.transaction() as s:
            await s.execute(delete(UserSession).where(UserSession.absolute_expires_at < now))
            user = await s.scalar(select(User).where(User.email == account))
            blocked = closed or user is None or not user.is_active or self._is_locked(user, now)
            checked_hash = None if blocked or user is None else user.password_hash
        # Outside the transaction: no row stays locked while the password is checked, so parallel
        # logins take the same time whether the account exists or not.
        valid, new_hash = False, None
        if checked_hash is None:
            await self._hash_work(passwords.spend_verification_time, password)
        else:
            valid, new_hash = await self._hash_work(
                passwords.verify_password, password, checked_hash
            )
        async with self._db.transaction() as s:
            user = await s.scalar(select(User).where(User.email == account).with_for_update())
            # What happened meanwhile counts: a lock, a deactivation or a new password.
            if (
                user is not None
                and checked_hash is not None
                and user.is_active
                and not self._is_locked(user, now)
                and user.password_hash == checked_hash
            ):
                if valid:
                    # failed_factor_count is reset only after a successful second factor.
                    user.failed_login_count = 0
                    if new_hash is not None:
                        user.password_hash = new_hash
                    stage: Stage = (
                        "totp_required"
                        if user.totp_secret_enc is not None
                        else "totp_setup_required"
                    )
                    outcome = self._new_session(s, user.id, stage, now)
                else:
                    self._count_failed_login(user, now)
        if outcome is None:
            if not closed:
                self._address_lock.failed(account, address)
            raise InvalidCredentialsError
        self._address_lock.succeeded(account, address)
        return outcome

    def _count_failed_login(self, user: User, now: datetime) -> None:
        """A wrong password, also when changing it: after very many from all addresses together,
        the whole account waits. One address alone is stopped much earlier."""
        user.failed_login_count += 1
        if user.failed_login_count >= self._settings.login_account_max_failures:
            user.locked_until = now + timedelta(minutes=self._settings.login_lock_minutes)
            user.failed_login_count = 0
            log.warning("auth.account_locked user_id=%s", user.id)

    async def change_password(
        self, session_id: uuid.UUID, current: str, new: str, address: str | None = None
    ) -> int:
        """A person changes their own password; the current one confirms it (11.12.2026).

        Wrong current passwords count like failed logins and lock the account the same way. Every
        other session of the person ends, this one stays. Returns the number of ended sessions.
        Raises SessionStageError, InvalidCredentialsError or PasswordPolicyError.
        """
        passwords.validate_new_password(new)
        now = _now()
        ended: int | None = None
        account: str | None = None
        async with self._db.transaction() as s:
            row = await self._session_in_stage(s, session_id, "authenticated")
            user = await s.get(User, row.user_id, with_for_update=True)
            closed = user is not None and self._address_lock.is_locked(user.email, address)
            if user is None or not user.is_active or closed or self._is_locked(user, now):
                await self._hash_work(passwords.spend_verification_time, current)
            else:
                account = user.email
                valid, _ = await self._hash_work(
                    passwords.verify_password, current, user.password_hash
                )
                if not valid:
                    self._count_failed_login(user, now)
                else:
                    same, _ = await self._hash_work(
                        passwords.verify_password, new, user.password_hash
                    )
                    if same:
                        msg = "Das neue Passwort muss sich vom bisherigen unterscheiden."
                        raise passwords.PasswordPolicyError(msg)
                    user.password_hash = await self._hash_work(passwords.hash_password, new)
                    user.failed_login_count = 0
                    result = await s.execute(
                        delete(UserSession).where(
                            UserSession.user_id == user.id, UserSession.id != session_id
                        )
                    )
                    ended = int(getattr(result, "rowcount", 0) or 0)
                    log.info("auth.password_changed user_id=%s ended_sessions=%d", user.id, ended)
        if ended is None:
            if account is not None:
                self._address_lock.failed(account, address)
            raise InvalidCredentialsError
        if account is not None:
            self._address_lock.succeeded(account, address)
        return ended

    # ----- sessions -------------------------------------------------------------------

    def _new_session(
        self, s: AsyncSession, user_id: uuid.UUID, stage: Stage, now: datetime
    ) -> NewSession:
        token = secrets.token_urlsafe(32)
        if stage == "authenticated":
            idle = now + timedelta(minutes=self._settings.session_idle_minutes)
            absolute = now + timedelta(hours=self._settings.session_absolute_hours)
        else:
            idle = absolute = now + timedelta(minutes=self._settings.pre_auth_minutes)
        row = UserSession(
            id=uuid.uuid4(),
            token_hash=_sha256(token),
            user_id=user_id,
            stage=stage,
            csrf_token=secrets.token_urlsafe(32),
            totp_attempts=0,
            last_seen_at=now,
            idle_expires_at=idle,
            absolute_expires_at=absolute,
        )
        s.add(row)
        return NewSession(token=token, session=_session_info(row))

    async def get_session(self, token: str) -> SessionInfo | None:
        now = _now()
        async with self._db.transaction() as s:
            row = await s.scalar(
                select(UserSession).where(UserSession.token_hash == _sha256(token))
            )
            if row is None:
                return None
            if row.idle_expires_at <= now or row.absolute_expires_at <= now:
                await s.delete(row)
                return None
            if row.stage == "authenticated" and now - row.last_seen_at >= _TOUCH_INTERVAL:
                row.last_seen_at = now
                row.idle_expires_at = min(
                    now + timedelta(minutes=self._settings.session_idle_minutes),
                    row.absolute_expires_at,
                )
            return _session_info(row)

    async def check_session(self, token: str) -> SessionInfo | None:
        """Like get_session, but never extends the session: an open live connection alone must
        not keep anyone signed in (decision 0040)."""
        now = _now()
        async with self._db.transaction() as s:
            row = await s.scalar(
                select(UserSession).where(UserSession.token_hash == _sha256(token))
            )
            if row is None or row.idle_expires_at <= now or row.absolute_expires_at <= now:
                return None
            return _session_info(row)

    async def end_session(self, token: str) -> None:
        async with self._db.transaction() as s:
            await s.execute(delete(UserSession).where(UserSession.token_hash == _sha256(token)))

    async def _session_in_stage(
        self, s: AsyncSession, session_id: uuid.UUID, stage: Stage
    ) -> UserSession:
        row = await s.get(UserSession, session_id, with_for_update=True)
        if row is None or row.stage != stage or row.absolute_expires_at <= _now():
            raise SessionStageError
        return row

    async def _count_failed_factor(self, s: AsyncSession, row: UserSession, user: User) -> None:
        """Count per session and per account; the account counter survives new logins."""
        row.totp_attempts += 1
        user.failed_factor_count += 1
        if user.failed_factor_count >= self._settings.login_max_failures:
            user.failed_factor_count = 0
            user.locked_until = _now() + timedelta(minutes=self._settings.login_lock_minutes)
            await s.execute(
                delete(UserSession).where(
                    UserSession.user_id == user.id, UserSession.stage != "authenticated"
                )
            )
            log.warning("auth.second_factor_locked user_id=%s", user.id)
        elif row.totp_attempts >= _MAX_FACTOR_ATTEMPTS:
            await s.delete(row)

    # ----- second factor --------------------------------------------------------------

    async def begin_totp_setup(self, session_id: uuid.UUID, setup_code: str) -> TotpSetup:
        """Show the secret only with the one-time code from the CLI (milestone 9): a password
        alone must not be enough to set up the second factor. Wrong codes count like wrong TOTP
        codes."""
        now = _now()
        outcome: TotpSetup | None = None
        async with self._db.transaction() as s:
            row = await self._session_in_stage(s, session_id, "totp_setup_required")
            user = await s.get_one(User, row.user_id, with_for_update=True)
            if self._is_locked(user, now):
                raise SessionStageError
            if not _setup_code_matches(user, setup_code, now):
                await self._count_failed_factor(s, row, user)
            else:
                secret = totp.new_secret()
                user.totp_pending_secret_enc = self._box.encrypt(
                    secret.encode(), _totp_aad(user.id)
                )
                uri = totp.provisioning_uri(secret, user.email)
                outcome = TotpSetup(
                    otpauth_uri=uri, secret=secret, qr_svg_data_uri=totp.qr_svg_data_uri(uri)
                )
        if outcome is None:
            raise InvalidSetupCodeError
        return outcome

    async def issue_setup_code(self, email: str) -> SetupCode | None:
        """A new one-time code for setting up the second factor, replacing an older one. None:
        the user is unknown or has set up the second factor already."""
        async with self._db.transaction() as s:
            user = await s.scalar(
                select(User).where(User.email == normalize_email(email)).with_for_update()
            )
            if user is None or user.totp_secret_enc is not None:
                return None
            # A setup begun with the old code cannot be finished any more (review M9).
            user.totp_pending_secret_enc = None
            return self._store_setup_code(user, totp.new_setup_code())

    def _store_setup_code(self, user: User, code: str) -> SetupCode:
        expires_at = _now() + timedelta(hours=self._settings.totp_setup_code_hours)
        user.setup_code_hash = _sha256(totp.normalize_recovery_code(code))
        user.setup_code_expires_at = expires_at
        return SetupCode(code=code, expires_at=expires_at)

    async def confirm_totp_setup(self, session_id: uuid.UUID, code: str) -> TotpEnabled:
        now = _now()
        outcome: TotpEnabled | None = None
        async with self._db.transaction() as s:
            row = await self._session_in_stage(s, session_id, "totp_setup_required")
            user = await s.get_one(User, row.user_id, with_for_update=True)
            if user.totp_pending_secret_enc is None or self._is_locked(user, now):
                raise SessionStageError
            # The setup code must still be valid: an expired one ends a setup that was begun.
            if user.setup_code_expires_at is None or user.setup_code_expires_at <= now:
                raise SessionStageError
            secret = self._box.decrypt(user.totp_pending_secret_enc, _totp_aad(user.id)).decode()
            timecode = totp.verify_code(secret, code, None)
            if timecode is None:
                await self._count_failed_factor(s, row, user)
            else:
                user.totp_secret_enc = user.totp_pending_secret_enc
                user.totp_pending_secret_enc = None
                user.totp_enabled_at = now
                # The setup code is used up.
                user.setup_code_hash = None
                user.setup_code_expires_at = None
                user.totp_last_timecode = timecode
                user.failed_factor_count = 0
                await s.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))
                codes = totp.new_recovery_codes()
                s.add_all(
                    RecoveryCode(
                        user_id=user.id, code_hash=_sha256(totp.normalize_recovery_code(c))
                    )
                    for c in codes
                )
                await s.delete(row)
                new = self._new_session(s, user.id, "authenticated", now)
                outcome = TotpEnabled(new_session=new, recovery_codes=tuple(codes))
        if outcome is None:
            raise InvalidSecondFactorError
        return outcome

    async def verify_second_factor(
        self, session_id: uuid.UUID, *, code: str | None = None, recovery_code: str | None = None
    ) -> NewSession:
        now = _now()
        outcome: NewSession | None = None
        async with self._db.transaction() as s:
            row = await self._session_in_stage(s, session_id, "totp_required")
            user = await s.get_one(User, row.user_id, with_for_update=True)
            if self._is_locked(user, now):
                raise SessionStageError
            accepted = False
            if code is not None and user.totp_secret_enc is not None:
                secret = self._box.decrypt(user.totp_secret_enc, _totp_aad(user.id)).decode()
                timecode = totp.verify_code(secret, code, user.totp_last_timecode)
                if timecode is not None:
                    user.totp_last_timecode = timecode
                    accepted = True
            elif recovery_code is not None:
                stored = await s.scalar(
                    select(RecoveryCode)
                    .where(
                        RecoveryCode.user_id == user.id,
                        RecoveryCode.code_hash
                        == _sha256(totp.normalize_recovery_code(recovery_code)),
                        RecoveryCode.used_at.is_(None),
                    )
                    .with_for_update()
                )
                if stored is not None:
                    stored.used_at = now
                    accepted = True
            if accepted:
                user.failed_factor_count = 0
                await s.delete(row)
                outcome = self._new_session(s, user.id, "authenticated", now)
            else:
                await self._count_failed_factor(s, row, user)
        if outcome is None:
            raise InvalidSecondFactorError
        return outcome

    # ----- users, roles, areas --------------------------------------------------------

    async def get_user_info(self, user_id: uuid.UUID) -> UserInfo | None:
        async with self._db.transaction() as s:
            user = await s.get(User, user_id)
            if user is None or not user.is_active:
                return None
            roles = await s.scalars(
                select(UserRole.role_code)
                .where(UserRole.user_id == user_id)
                .order_by(UserRole.role_code)
            )
            areas = await s.scalars(
                select(UserArea.area_code)
                .where(UserArea.user_id == user_id)
                .order_by(UserArea.area_code)
            )
            return UserInfo(
                id=user.id,
                email=user.email,
                display_name=user.display_name,
                roles=tuple(roles),
                areas=tuple(areas),
            )

    async def get_display_name(self, user_id: uuid.UUID) -> str | None:
        """Also for inactive accounts, unlike get_user_info. None: there is no such account."""
        async with self._db.transaction() as s:
            name: str | None = await s.scalar(select(User.display_name).where(User.id == user_id))
            return name

    async def create_user(
        self,
        email: str,
        display_name: str,
        password: str,
        roles: tuple[str, ...],
        areas: tuple[str, ...],
    ) -> uuid.UUID:
        password_hash = await self._hash_work(passwords.hash_password, password)
        async with self._db.transaction() as s:
            normalized = normalize_email(email)
            if await s.scalar(select(User.id).where(User.email == normalized)) is not None:
                raise UserExistsError(normalized)
            known_roles = set(await s.scalars(select(Role.code)))
            known_areas = set(await s.scalars(select(Area.code)))
            unknown = (set(roles) - known_roles) | (set(areas) - known_areas)
            if unknown:
                raise UnknownReferenceError(", ".join(sorted(unknown)))
            user = User(email=normalized, display_name=display_name, password_hash=password_hash)
            s.add(user)
            await s.flush()
            s.add_all(UserRole(user_id=user.id, role_code=r) for r in roles)
            s.add_all(UserArea(user_id=user.id, area_code=a) for a in areas)
            return user.id

    async def grant_role(self, email: str, role: str) -> bool:
        """Adds a role to an existing user. False: there is no such user."""
        async with self._db.transaction() as s:
            if await s.scalar(select(Role.code).where(Role.code == role)) is None:
                raise UnknownReferenceError(role)
            user_id = await s.scalar(select(User.id).where(User.email == normalize_email(email)))
            if user_id is None:
                return False
            if await s.get(UserRole, (user_id, role)) is None:
                s.add(UserRole(user_id=user_id, role_code=role))
            return True

    async def revoke_role(self, email: str, role: str) -> bool:
        """Removes a role; it takes effect with the next request. False: there is no such user."""
        async with self._db.transaction() as s:
            user_id = await s.scalar(select(User.id).where(User.email == normalize_email(email)))
            if user_id is None:
                return False
            await s.execute(
                delete(UserRole).where(UserRole.user_id == user_id, UserRole.role_code == role)
            )
            return True

    async def set_password(self, email: str, password: str) -> bool:
        password_hash = await self._hash_work(passwords.hash_password, password)
        async with self._db.transaction() as s:
            user = await s.scalar(select(User).where(User.email == normalize_email(email)))
            if user is None:
                return False
            user.password_hash = password_hash
            user.failed_login_count = 0
            user.failed_factor_count = 0
            user.locked_until = None
            await s.execute(delete(UserSession).where(UserSession.user_id == user.id))
            return True

    async def reset_second_factor(self, email: str) -> bool:
        async with self._db.transaction() as s:
            user = await s.scalar(select(User).where(User.email == normalize_email(email)))
            if user is None:
                return False
            user.totp_secret_enc = None
            user.totp_pending_secret_enc = None
            user.totp_enabled_at = None
            user.totp_last_timecode = None
            # Setting up again needs a new code (python -m app.auth.cli setup-code).
            user.setup_code_hash = None
            user.setup_code_expires_at = None
            user.failed_factor_count = 0
            await s.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))
            await s.execute(delete(UserSession).where(UserSession.user_id == user.id))
            return True

    async def seed_test_users(self, password: str) -> list[str]:
        """Create the fictitious local test users if missing (never in production). Those without
        a second factor get the password as their setup code again, at every start."""
        if self._settings.app_env == "production":
            msg = "seeding test users is disabled in production"
            raise RuntimeError(msg)
        created: list[str] = []
        for email, name, roles, areas in TEST_USERS:
            try:
                await self.create_user(email, name, password, roles, areas)
            except UserExistsError:
                # Test users from before a new role get it at the next start.
                for role in roles:
                    await self.grant_role(email, role)
            else:
                created.append(email)
            async with self._db.transaction() as s:
                user = await s.scalar(
                    select(User).where(User.email == normalize_email(email)).with_for_update()
                )
                if user is not None and user.totp_secret_enc is None:
                    self._store_setup_code(user, password)
        return created

    # ----- data subject rights (export and erasure per person) ------------------------

    async def export_person(self, email: str) -> dict[str, object] | None:
        """All personal data held by the auth module, without secrets and hashes."""
        async with self._db.transaction() as s:
            user = await s.scalar(select(User).where(User.email == normalize_email(email)))
            if user is None:
                return None
            roles = list(
                await s.scalars(select(UserRole.role_code).where(UserRole.user_id == user.id))
            )
            areas = list(
                await s.scalars(select(UserArea.area_code).where(UserArea.user_id == user.id))
            )
            sessions = await s.scalars(select(UserSession).where(UserSession.user_id == user.id))
            codes = list(
                await s.scalars(select(RecoveryCode).where(RecoveryCode.user_id == user.id))
            )
            return {
                "module": "auth",
                "user": {
                    "id": str(user.id),
                    "email": user.email,
                    "display_name": user.display_name,
                    "is_active": user.is_active,
                    "created_at": user.created_at.isoformat(),
                    "updated_at": user.updated_at.isoformat(),
                    "failed_login_count": user.failed_login_count,
                    "failed_factor_count": user.failed_factor_count,
                    "locked_until": _iso(user.locked_until),
                    "second_factor_enabled_at": _iso(user.totp_enabled_at),
                },
                "roles": roles,
                "areas": areas,
                "recovery_codes": {
                    "unused": sum(1 for c in codes if c.used_at is None),
                    "used_at": [_iso(c.used_at) for c in codes if c.used_at is not None],
                },
                "sessions": [
                    {
                        "stage": row.stage,
                        "created_at": row.created_at.isoformat(),
                        "last_seen_at": row.last_seen_at.isoformat(),
                        "idle_expires_at": row.idle_expires_at.isoformat(),
                        "absolute_expires_at": row.absolute_expires_at.isoformat(),
                    }
                    for row in sessions
                ],
            }

    async def delete_person(self, email: str) -> bool:
        """Delete the user; sessions, recovery codes and assignments go via ON DELETE CASCADE."""
        async with self._db.transaction() as s:
            deleted = await s.scalars(
                delete(User).where(User.email == normalize_email(email)).returning(User.id)
            )
            return len(deleted.all()) > 0

    async def purge_expired_sessions(self) -> int:
        async with self._db.transaction() as s:
            deleted = await s.scalars(
                delete(UserSession)
                .where(UserSession.absolute_expires_at < _now())
                .returning(UserSession.id)
            )
            return len(deleted.all())
