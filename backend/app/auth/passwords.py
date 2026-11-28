"""Password hashing with Argon2id via pwdlib (RFC 9106 parameters, above the OWASP minimum)."""

from pwdlib import PasswordHash

MIN_LENGTH = 12
MAX_LENGTH = 128

_hasher = PasswordHash.recommended()
_DUMMY_HASH = _hasher.hash("dummy-value-for-constant-time-checks")


class PasswordPolicyError(ValueError):
    """The password does not meet the policy."""


def validate_new_password(password: str) -> None:
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        msg = f"Das Passwort muss {MIN_LENGTH} bis {MAX_LENGTH} Zeichen lang sein."
        raise PasswordPolicyError(msg)


def hash_password(password: str) -> str:
    validate_new_password(password)
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> tuple[bool, str | None]:
    """Verify; returns a new hash when the hashing parameters changed."""
    return _hasher.verify_and_update(password, password_hash)


def spend_verification_time(password: str) -> None:
    """Equalize response time for unknown users (prevents user enumeration)."""
    _hasher.verify(password, _DUMMY_HASH)
