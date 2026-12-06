"""Data types and errors of the auth module (re-exported by app.auth.interface)."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

Stage = Literal["totp_required", "totp_setup_required", "authenticated"]

ROLE_EMPLOYEE = "employee"
ROLE_ACCOUNTING = "accounting"
ROLE_MANAGEMENT = "management"
# Changes the operating settings (decisions 0034, 0046); given only by the CLI.
ROLE_ADMIN = "admin"
AREA_SUPPORT = "support"
AREA_FINANCE = "finance"


class AuthError(Exception):
    """Base class of all auth errors."""


class InvalidCredentialsError(AuthError):
    """Unknown user, wrong password, inactive or locked account (deliberately not distinguished)."""


class InvalidSecondFactorError(AuthError):
    """Wrong, reused or expired TOTP or recovery code."""


class InvalidSetupCodeError(AuthError):
    """Wrong or expired code for setting up the second factor."""


class SessionStageError(AuthError):
    """The session is missing or not in the stage required for this step."""


class UserExistsError(AuthError):
    """A user with this e-mail address already exists."""


class UnknownReferenceError(AuthError):
    """Unknown role or area code."""


@dataclass(frozen=True, slots=True)
class UserInfo:
    id: uuid.UUID
    email: str
    display_name: str
    roles: tuple[str, ...]
    areas: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SessionInfo:
    id: uuid.UUID
    user_id: uuid.UUID
    stage: Stage
    csrf_token: str


@dataclass(frozen=True, slots=True)
class NewSession:
    token: str
    session: SessionInfo


@dataclass(frozen=True, slots=True)
class TotpSetup:
    otpauth_uri: str
    secret: str
    qr_svg_data_uri: str


@dataclass(frozen=True, slots=True)
class TotpEnabled:
    new_session: NewSession
    recovery_codes: tuple[str, ...]


@dataclass(frozen=True)
class SetupCode:
    """One-time code to set up the second factor; only its hash is stored (milestone 9)."""

    code: str
    expires_at: datetime
