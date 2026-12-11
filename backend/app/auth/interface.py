"""Public interface of the auth module.

Other modules use only this file: password login, second factor (TOTP), server-side sessions,
roles and areas as well as export and erasure per person.
"""

from app.auth.passwords import PasswordPolicyError
from app.auth.service import AuthService
from app.auth.types import (
    AREA_FINANCE,
    AREA_SUPPORT,
    ROLE_ACCOUNTING,
    ROLE_ADMIN,
    ROLE_EMPLOYEE,
    ROLE_MANAGEMENT,
    AuthError,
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

__all__ = [
    "AREA_FINANCE",
    "AREA_SUPPORT",
    "ROLE_ACCOUNTING",
    "ROLE_ADMIN",
    "ROLE_EMPLOYEE",
    "ROLE_MANAGEMENT",
    "AuthError",
    "AuthService",
    "InvalidCredentialsError",
    "InvalidSecondFactorError",
    "InvalidSetupCodeError",
    "NewSession",
    "PasswordPolicyError",
    "SessionInfo",
    "SessionStageError",
    "SetupCode",
    "Stage",
    "TotpEnabled",
    "TotpSetup",
    "UnknownReferenceError",
    "UserExistsError",
    "UserInfo",
]
